"""Small defensive HTTP boundary and privacy-preserving sampled security events."""
import json
import ipaddress
from collections import OrderedDict
from contextlib import closing
import logging
import math
import re
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

MAX_BODY = 14 * 1024 * 1024  # includes base64 and bounded JSON metadata
MAX_DEPTH = 32
MAX_NODES = 200_000
EVENTS = frozenset({"boundary-rejected", "authentication-rejected",
                    "authorization-denied", "input-rejected", "internal-error", "rate-limited"})
TOKEN = re.compile(r"(?i:Bearer) ([a-zA-Z0-9_-]{43})\Z")


class RequestRejected(ValueError):
    def __init__(self, message, status="400 Bad Request"):
        super().__init__(message)
        self.status = status


class RateLimited(RequestRejected):
    def __init__(self, retry_after):
        super().__init__("Workspace is busy. Wait briefly and try again.", "429 Too Many Requests")
        self.retry_after = retry_after


class TokenBuckets:
    """Bounded, thread-safe, in-process quotas. No raw bearer keys or disk state."""
    def __init__(self, capacity, period=60, max_keys=2048, clock=time.monotonic):
        self.capacity, self.period, self.max_keys = capacity, period, max_keys
        self.clock = clock
        self.lock = threading.Lock()
        self.entries = OrderedDict()

    def consume(self, key):
        with self.lock:
            now = self.clock()
            if key not in self.entries:
                # Entries ordered by last access; a full refill makes them disposable.
                while self.entries and now - next(iter(self.entries.values()))[1] >= self.period:
                    self.entries.popitem(last=False)
                if len(self.entries) >= self.max_keys:
                    raise RateLimited(max(1, math.ceil(self.period - (now - next(iter(self.entries.values()))[1]))))
                balance, last = self.capacity, now
            else:
                balance, last = self.entries.pop(key)
            balance = min(self.capacity, balance + max(0, now-last)*self.capacity/self.period)
            if balance < 1:
                self.entries[key] = (balance, now)
                raise RateLimited(max(1, math.ceil((1-balance)*self.period/self.capacity)))
            self.entries[key] = (balance-1, now)


EXPENSIVE_ROUTES = frozenset({
    "/api/preview", "/api/import", "/api/batch-import", "/api/sample",
    "/api/sql-export-preview", "/api/sql-export-download", "/api/transform-preview",
    "/api/transform-save", "/api/relationship-preview", "/api/workbook",
    "/api/inventory-movement-preview", "/api/inventory-movement-save", "/api/inventory-forecast",
    "/api/document-converter-preview", "/api/document-converter-download",
})


class RequestQuotas:
    def __init__(self):
        self.global_api = TokenBuckets(600, max_keys=1)
        self.peers = TokenBuckets(240)
        self.accounts = TokenBuckets(120)
        self.expensive = TokenBuckets(30)

    def before_auth(self, environ):
        self.global_api.consume("api")
        # Only transport peer, never caller-supplied forwarding headers.
        try:
            peer = str(ipaddress.ip_address(environ.get("REMOTE_ADDR", "")))
        except ValueError:
            peer = "unknown"
        self.peers.consume(peer)

    def authenticated(self, who, path):
        self.accounts.consume(who)
        if path in EXPENSIVE_ROUTES:
            self.expensive.consume(who)


def bearer(header):
    match = TOKEN.fullmatch(header) if isinstance(header, str) else None
    if match is None:
        raise PermissionError()
    return match.group(1)


def trusted_boundary(environ, origin):
    return (environ.get("HTTP_HOST") == urlsplit(origin).netloc
            and environ.get("HTTP_ORIGIN", origin) == origin
            and environ.get("HTTP_SEC_FETCH_SITE") not in {"cross-site", "same-site"})


def shared_origin_valid(origin):
    if not isinstance(origin, str) or any(c.isspace() or ord(c) < 32 for c in origin):
        return False
    try:
        u = urlsplit(origin)
        port = u.port
        return bool(u.scheme == "https" and u.hostname and not u.path
                    and not u.query and not u.fragment and not u.username
                    and not u.password and "@" not in u.netloc
                    and (port is None or 1 <= port <= 65535))
    except ValueError:
        return False


def headers(shared=False):
    result = [("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
              ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
              ("Cross-Origin-Opener-Policy", "same-origin"),
              ("Cross-Origin-Resource-Policy", "same-origin"),
              ("X-Permitted-Cross-Domain-Policies", "none"),
              ("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()"),
              ("Content-Security-Policy",
               "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
               "img-src 'self' data: blob:; object-src 'none'; frame-src 'none'; "
               "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; worker-src 'none'")]
    if shared:
        result.append(("Strict-Transport-Security", "max-age=86400"))
    return result


def unique_object(pairs):
    ret = {}
    for key, value in pairs:
        if key in ret:
            raise RequestRejected("Duplicate JSON field names are not allowed.")
        ret[key] = value
    return ret


def no_constant(_):
    raise RequestRejected("Non-finite JSON numbers are not allowed.")


def read_json(environ):
    media = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
    encoding = environ.get("HTTP_CONTENT_ENCODING", "identity").strip().lower()
    if media != "application/json" or encoding != "identity":
        raise RequestRejected("Use an uncompressed UTF-8 JSON request.", "415 Unsupported Media Type")
    length = environ.get("CONTENT_LENGTH", "")
    if not isinstance(length, str) or not re.fullmatch(r"[0-9]{1,12}", length):
        raise RequestRejected("Invalid request length.")
    count = int(length)
    if count > MAX_BODY:
        raise RequestRejected("Request exceeds the import limit.", "413 Payload Too Large")
    if count <= 0:
        raise RequestRejected("Expected a JSON request.")
    raw = environ["wsgi.input"].read(count)
    if len(raw) != count:
        raise RequestRejected("Incomplete request body.")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                           parse_constant=no_constant)
    except RequestRejected:
        raise
    except (ValueError, UnicodeError, RecursionError):
        raise RequestRejected("Malformed JSON request.") from None
    if not isinstance(value, dict):
        raise RequestRejected("Expected a JSON object.")
    pending = [(value, 0)]
    visited = 0
    while pending:
        item, depth = pending.pop()
        visited += 1
        if depth > MAX_DEPTH or visited > MAX_NODES:
            raise RequestRejected("JSON request is too complex.")
        if isinstance(item, float) and not math.isfinite(item):
            raise RequestRejected("Non-finite JSON numbers are not allowed.")
        if isinstance(item, str) and re.search(r'[\ud800-\udfff]', item):
            raise RequestRejected("JSON strings must contain valid Unicode.")
        if isinstance(item, dict):
            if any(not key.isprintable() for key in item):
                raise RequestRejected("JSON field names must be printable.")
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
    return value


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS security_event_samples(
        minute TEXT NOT NULL, category TEXT NOT NULL, samples INTEGER NOT NULL,
        PRIMARY KEY(minute,category))""")


class SecurityEvents:
    """At most one observed sample/category/minute/process; never log raw requests."""
    def __init__(self, path):
        self.path = path
        self.last = {}
        self.lock = threading.Lock()

    def record(self, category):
        if category not in EVENTS:
            return
        now = time.monotonic()
        with self.lock:
            if now - self.last.get(category, -1e9) < 60:
                return
            self.last[category] = now
        # Logging is deliberately best-effort and bounded. Denials never become allowed
        # because an event cannot be persisted; a busy database doesn't stall workers.
        moment = datetime.now(UTC)
        minute = moment.strftime("%Y-%m-%dT%H:%MZ")
        cutoff = (moment - timedelta(days=14)).strftime("%Y-%m-%dT%H:%MZ")
        try:
            with closing(sqlite3.connect(self.path, timeout=0.1)) as db, db:
                db.execute("DELETE FROM security_event_samples WHERE minute < ?", (cutoff,))
                db.execute("""INSERT INTO security_event_samples VALUES(?,?,1)
                    ON CONFLICT(minute,category) DO UPDATE SET samples=samples+1""", (minute, category))
        except sqlite3.Error:
            logging.getLogger("omni.security").warning("Could not save sampled security event: %s", category)


def status(db):
    cutoff = (datetime.now(UTC)-timedelta(days=14)).strftime("%Y-%m-%dT%H:%MZ")
    return {"sampled_only": True, "retention_days": 14,
            "events": [dict(row) for row in db.execute(
                """SELECT category,SUM(samples) AS samples,MAX(minute) AS last_seen_utc
                   FROM security_event_samples WHERE minute>=? GROUP BY category ORDER BY category""",
                (cutoff,))]}
