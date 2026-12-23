"""Defensive HTTP boundary tests, using only a disposable local workspace."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch
import base64

import app
import security_controls as security
import store
import test_workspace


class HardenedBoundary(unittest.TestCase):
    def setUp(self):
        self.fx = test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def request(self, raw=b"{}", **changes):
        env = {"HTTP_HOST": "localhost", "HTTP_AUTHORIZATION": "Bearer " + self.fx.owner,
               "PATH_INFO": "/api/inventory-stores", "REQUEST_METHOD": "POST",
               "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(raw)),
               "wsgi.input": io.BytesIO(raw)}
        env.update(changes)
        response = []
        data = b"".join(self.fx.api(env, lambda s, h: response.append((int(s[:3]),dict(h)))))
        return response[0][0], response[0][1], data

    def test_auth_and_origin_boundary_fail_closed(self):
        for changes in (
            {"HTTP_AUTHORIZATION": self.fx.owner},
            {"HTTP_AUTHORIZATION": "Bearer " + self.fx.owner + " "},
            {"HTTP_AUTHORIZATION": "Bearer invalid"},
            {"HTTP_HOST": "other.invalid"},
            {"HTTP_ORIGIN": "https://other.invalid"},
            {"HTTP_SEC_FETCH_SITE": "cross-site"},
        ):
            status, headers, data = self.request(**changes)
            self.assertEqual(status,403, data)
            self.assertNotIn(self.fx.owner.encode(), data)
            self.assertEqual(headers["Cache-Control"],"no-store")
        self.assertEqual(self.fx.call("inventory-stores")["stores"], [])

    def test_json_rejects_ambiguous_or_unbounded_inputs(self):
        invalid = [b'{"store":1,"store":2}',b'{"test":NaN}',b'{"test":1e999}',
                   b'{"test":"\\ud800"}',b'{"test":'+b'['*33+b'0'+b']'*33+b'}',
                   b'{"bad":\xff}', b'[]', b'{"test":']
        for data in invalid:
            self.assertEqual(self.request(data)[0],400,data[:100])
        self.assertEqual(self.request(CONTENT_LENGTH=str(security.MAX_BODY+1))[0],413)
        self.assertEqual(self.request(CONTENT_LENGTH="99")[0],400)
        self.assertEqual(self.request(CONTENT_TYPE="text/plain")[0],415)
        self.assertEqual(self.request(HTTP_CONTENT_ENCODING="gzip")[0],415)
        self.assertEqual(self.fx.call("inventory-stores")["stores"],[])

    def test_security_headers_and_https_settings(self):
        status, headers, _ = self.request(b"",PATH_INFO="/",REQUEST_METHOD="GET")
        self.assertEqual(status,200)
        self.assertEqual(headers["X-Frame-Options"],"DENY")
        self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
        self.assertEqual(headers["Cross-Origin-Resource-Policy"],"same-origin")
        self.assertIn("camera=()",headers["Permissions-Policy"])
        self.assertNotIn("Strict-Transport-Security",headers)
        self.assertIn("Strict-Transport-Security",dict(security.headers(True)))
        self.assertTrue(security.shared_origin_valid("https://example.test:8443"))
        for url in ("http://example.test","https://example.test/path","https://example.test#fragment",
                    "https://example.test?q=x","https://u:p@example.test","https://example.test:99999"):
            self.assertFalse(security.shared_origin_valid(url), url)

    def test_sampled_log_is_bounded_and_contains_no_credentials(self):
        for _ in range(5):
            self.request(HTTP_AUTHORIZATION="Bearer bad")
        self.request(HTTP_HOST="wrong.invalid")
        self.request(b'{"x":1,"x":2}')
        self.fx.call("inventory-list",{"store":99},status=403)
        with contextlib.closing(store.connect(self.fx.db)) as db:
            data=security.status(db)
            self.assertTrue(data["sampled_only"])
            categories={r["category"]:r["samples"] for r in data["events"]}
            self.assertEqual(categories, {"authentication-rejected":1,"authorization-denied":1,
                                          "boundary-rejected":1,"input-rejected":1})
            serialized=json.dumps(data)
            for forbidden in (self.fx.owner,"bad","wrong.invalid","\"x\""):
                self.assertNotIn(forbidden,serialized)

    def test_key_revoked_during_parse_cannot_publish(self):
        original_parse = app.parse
        for route in ("import", "batch-import"):
            raw = b"sku,quantity\nA01,4\n"
            key = self.fx.owner
            def revoke_while_parsing(name, data, isolated=False):
                result = original_parse(name, data, isolated)
                with contextlib.closing(store.connect(self.fx.db)) as db, db:
                    store.revoke_key(db, "acme", "owner")
                return result
            payload = {"name": route+".csv", "data":base64.b64encode(raw).decode()}
            if route == "import":
                payload.update(base=None, config=app.defaults(original_parse("safe.csv", raw)[0], "reference"))
            with patch("app.parse", side_effect=revoke_while_parsing):
                self.fx.call(route,payload,key=key,status=403)
            with contextlib.closing(store.connect(self.fx.db)) as db, db:
                self.fx.owner = store.issue(db, "acme", "owner")
                self.assertEqual(db.execute("SELECT count(*) FROM sources").fetchone()[0],0)

if __name__=="__main__":
    unittest.main()
