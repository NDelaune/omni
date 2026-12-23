"""Authenticated offline Omni backup and restore (version 1 envelope)."""

import argparse
from contextlib import closing
from datetime import UTC, datetime
import getpass
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import tempfile
import time
import warnings

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from scripts.workspace_backup import check_workspace, require_vacant


MAGIC = b"OMNI-BACKUP\x01"
SALT_LEN = 16
NONCE_LEN = 12
TAG_LEN = 16
HEADER_LEN = len(MAGIC) + SALT_LEN + NONCE_LEN
MAX_DB_BYTES = 64 * 1024 * 1024
MAX_BACKUP_BYTES = HEADER_LEN + MAX_DB_BYTES + TAG_LEN
SQLITE_HEADER = b"SQLite format 3\x00"
TIMEOUT = 60


def _key(passphrase, salt):
    if not isinstance(passphrase, str) or len(passphrase) < 16:
        raise ValueError("Use a unique passphrase of at least 16 characters.")
    password = passphrase.encode("utf-8")
    if len(password) > 1024:
        raise ValueError("Passphrase exceeds the supported length.")
    return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password)


def _snapshot_header(data, *, normalize=False):
    if not 100 <= len(data) <= MAX_DB_BYTES or not data.startswith(SQLITE_HEADER):
        raise ValueError("Workspace snapshot is not a supported SQLite database.")
    page_size = int.from_bytes(data[16:18], "big")
    if page_size == 1:
        page_size = 65536
    if page_size < 512 or page_size > 65536 or page_size & (page_size - 1):
        raise ValueError("Workspace has an invalid page size.")
    if len(data) % page_size:
        raise ValueError("Workspace snapshot contains an incomplete SQLite page.")
    if data[18:20] == b"\x01\x01":
        return data
    # SQLite's documented deserialize workaround applies to a consistent
    # trusted backup snapshot, never an unauthenticated file or WAL file.
    # https://www.sqlite.org/c3ref/deserialize.html
    if normalize and data[18:20] == b"\x02\x02":
        return data[:18] + b"\x01\x01" + data[20:]
    raise ValueError("Only standalone rollback-mode snapshots can be restored.")


def _memory():
    if not hasattr(sqlite3.Connection, "serialize") or not hasattr(sqlite3.Connection, "deserialize"):
        raise ValueError("This Python SQLite build lacks in-memory serialization. Use supported Python 3.11+.")
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA foreign_keys=ON")
    deadline = time.monotonic() + TIMEOUT
    db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
    return db


def _snapshot(source):
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Select a regular Omni workspace file.")
    if source.stat().st_size > MAX_DB_BYTES:
        raise ValueError("Workspace exceeds the 64 MiB in-memory backup limit.")
    with (
        closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=15)) as src,
        closing(_memory()) as dst,
    ):
        src.execute("PRAGMA trusted_schema=OFF")
        src.execute("PRAGMA temp_store=MEMORY")
        page_size = src.execute("PRAGMA page_size").fetchone()[0]
        if src.execute("PRAGMA page_count").fetchone()[0] * page_size > MAX_DB_BYTES:
            raise ValueError("Workspace exceeds the 64 MiB in-memory backup limit.")
        deadline = time.monotonic() + TIMEOUT

        def progress(_status, _remaining, total):
            if total * page_size > MAX_DB_BYTES:
                raise ValueError("Workspace exceeds the 64 MiB in-memory backup limit.")
            if time.monotonic() > deadline:
                raise TimeoutError("SQLite backup did not finish in time.")

        src.backup(dst, pages=32, progress=progress, sleep=0.1)
        check_workspace(dst)
        return _snapshot_header(dst.serialize(), normalize=True)


def _checked_database(data):
    """Open authenticated or locally generated snapshot in memory, fail closed."""
    data = _snapshot_header(data)
    db = _memory()
    try:
        db.deserialize(data)
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        check_workspace(db)
        return db
    except Exception:
        db.close()
        raise


def _destination(path):
    path = Path(path)
    path = path.parent.resolve(strict=True) / path.name
    require_vacant(path)
    return path


def _publish(data, destination):
    """Flush data before atomically creating a new same-volume hard link."""
    with tempfile.TemporaryDirectory(prefix=".omni-encrypted-", dir=destination.parent) as tmp:
        staging = Path(tmp) / "staged"
        fd = os.open(staging, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        require_vacant(destination)
        os.link(staging, destination)


def backup(source, destination, passphrase):
    """Take a committed SQLite snapshot and publish only authenticated ciphertext."""
    destination = _destination(destination)
    if destination.suffix != ".omni-backup":
        raise ValueError("Encrypted backup destination must end in .omni-backup.")
    salt = secrets.token_bytes(SALT_LEN)
    nonce = secrets.token_bytes(NONCE_LEN)
    key = _key(passphrase, salt)
    data = _snapshot(source)
    # Verify that the standalone snapshot can actually be opened in memory.
    with closing(_checked_database(data)):
        pass
    header = MAGIC + salt + nonce
    ciphertext = AESGCM(key).encrypt(nonce, data, header)
    _publish(header + ciphertext, destination)
    return destination


def _read_backup(source, passphrase):
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Select a regular encrypted backup file.")
    with source.open("rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Select a regular encrypted backup file.")
        data = stream.read(MAX_BACKUP_BYTES + 1)
    if not HEADER_LEN + 100 + TAG_LEN <= len(data) <= MAX_BACKUP_BYTES:
        raise ValueError("Encrypted backup size is invalid or exceeds the 64 MiB limit.")
    if not data.startswith(MAGIC):
        raise ValueError("Not a supported Omni encrypted backup format.")
    salt = data[len(MAGIC):len(MAGIC) + SALT_LEN]
    nonce = data[len(MAGIC) + SALT_LEN:HEADER_LEN]
    try:
        return AESGCM(_key(passphrase, salt)).decrypt(nonce, data[HEADER_LEN:], data[:HEADER_LEN])
    except InvalidTag:
        raise ValueError("Backup authentication failed: wrong passphrase or changed backup.") from None


def verify(source, passphrase):
    with closing(_checked_database(_read_backup(source, passphrase))):
        pass


def _revoke_all(db):
    """Preserve records and audit history, invalidate every earlier bearer key."""
    rows = db.execute("SELECT tenant, user FROM accounts").fetchall()
    timestamp = datetime.now(UTC).isoformat(timespec="seconds")
    # Require ordinary expected tables. A backup is trusted and authenticated,
    # not a mechanism to open arbitrary third-party SQLite files.
    db.execute("""CREATE TABLE IF NOT EXISTS account_key_state (
        tenant TEXT, user TEXT, expires_at TEXT, revoked_at TEXT,
        PRIMARY KEY(tenant,user), FOREIGN KEY(tenant,user)
            REFERENCES accounts(tenant,user) ON DELETE CASCADE
    )""")
    db.execute("PRAGMA secure_delete=ON")
    page_size = db.execute("PRAGMA page_size").fetchone()[0]
    db.execute(f"PRAGMA max_page_count={MAX_DB_BYTES // page_size}")
    with db:
        for tenant, user in rows:
            # Replacing the stored hash as well as revoking the account means
            # even legacy or accidentally reactivated state cannot use old keys.
            changed = db.execute("UPDATE accounts SET token=? WHERE tenant=? AND user=?",
                                 (secrets.token_hex(32), tenant, user)).rowcount
            if changed != 1:
                raise ValueError("Backup contains an invalid account identity.")
            db.execute("""INSERT INTO account_key_state(tenant,user,expires_at,revoked_at)
                        VALUES(?,?,NULL,?) ON CONFLICT(tenant,user) DO UPDATE SET
                        expires_at=NULL,revoked_at=excluded.revoked_at""",
                       (tenant, user, timestamp))
            db.execute("INSERT INTO audit VALUES(?,?,?,?,?)",
                       (tenant, user, "restore-key-revoked", None, timestamp))
        if db.execute("""SELECT 1 FROM accounts a LEFT JOIN account_key_state s
                      ON a.tenant=s.tenant AND a.user=s.user
                      WHERE s.revoked_at IS NULL LIMIT 1""").fetchone():
            raise ValueError("Could not revoke every restored account.")
    check_workspace(db)
    return len(rows)


def restore(source, destination, passphrase):
    """Create a fresh offline plaintext workspace after authenticating the backup."""
    destination = _destination(destination)
    if destination.suffix.lower() not in {".sqlite", ".sqlite3", ".db"}:
        raise ValueError("Restore destination must be a new SQLite database path.")
    with closing(_checked_database(_read_backup(source, passphrase))) as db:
        revoked = _revoke_all(db)
        snapshot = _snapshot_header(db.serialize())
    # Only the restore output and transient staging file are plaintext.
    # Both are written to the operator's protected destination directory.
    _publish(snapshot, destination)
    return revoked


def _hidden_prompt(operation):
    # Refuse getpass' echoing fallback (for example redirected stdin).
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        phrase = getpass.getpass("Backup passphrase (hidden): ")
        if operation == "backup":
            if getpass.getpass("Repeat passphrase (hidden): ") != phrase:
                raise ValueError("Passphrases do not match.")
        return phrase


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    make = commands.add_parser("backup", help="Create a new encrypted backup.")
    make.add_argument("source", type=Path)
    make.add_argument("destination", type=Path)
    check = commands.add_parser("verify", help="Check a trusted backup entirely in memory.")
    check.add_argument("source", type=Path)
    recover = commands.add_parser("restore", help="Restore to a fresh offline database; revoke all keys.")
    recover.add_argument("source", type=Path)
    recover.add_argument("destination", type=Path)
    recover.add_argument("--offline", action="store_true", required=True,
                         help="I will keep this new database offline until access is reconciled.")
    args = parser.parse_args(argv)
    try:
        phrase = _hidden_prompt(args.operation)
        if args.operation == "backup":
            backup(args.source, args.destination, phrase)
            print("Authenticated encrypted backup created; no existing file replaced.")
        elif args.operation == "verify":
            verify(args.source, phrase)
            print("Backup authenticated; SQLite and Omni integrity checks passed.")
        else:
            count = restore(args.source, args.destination, phrase)
            print(f"Offline restore created; {count} saved account keys invalidated. "
                  "Reconcile access before issuing fresh keys or starting Omni.")
    except (OSError, sqlite3.Error, ValueError, getpass.GetPassWarning, EOFError,
            KeyboardInterrupt) as exc:
        # SQLite errors can contain details of a corrupt or unexpected schema.
        # Never print such details, the passphrase, or decrypted data.
        if isinstance(exc, ValueError):
            parser.exit(1, f"Omni encrypted {args.operation} failed: {exc}\n")
        parser.exit(1, f"Omni encrypted {args.operation} failed; no existing file replaced. "
                    "Use a private interactive terminal and check paths/database integrity.\n")


if __name__ == "__main__":
    main()
