"""Local pilot upload sessions and verified generated files."""
import base64
import contextlib
import hashlib
import io
import json
import unittest
from unittest.mock import patch
from openpyxl import load_workbook
import app
import large_file_jobs as jobs
import store
import test_workspace


class LargeUpload(unittest.TestCase):
    def setUp(self):
        self.fx=test_workspace.Workspace()
        self.fx.setUp();self.addCleanup(self.fx.doCleanups)
        self.fx.api=app.Application(self.fx.db,"http://localhost",large_file_pilot=True)

    def start(self,raw=b"sku,qty\n00042,12\n",name="practice.csv"):
        job=self.fx.call("large-files-create",{"name":name,"size":len(raw)})["id"]
        chunk={"job":job,"index":0,"data":base64.b64encode(raw).decode(),
               "digest":hashlib.sha256(raw).hexdigest()}
        return job,chunk

    def test_flag_disabled_and_shared_reject(self):
        for api in (app.Application(self.fx.db,"http://localhost"),
                    app.Application(self.fx.db,"http://localhost",shared=True,large_file_pilot=True)):
            self.fx.api=api
            self.fx.call("large-files",status=403)

    def test_replay_restart_revocation_confirm_and_verified_files(self):
        job,chunk=self.start()
        self.fx.call("large-files-append",{**chunk,"digest":"0"*64},status=400)
        self.fx.call("large-files-append",chunk,key=self.fx.outsider,status=403)
        self.fx.call("large-files-finish",{"job":job,"confirm":True},status=400)
        a=self.fx.call("large-files-append",chunk)
        self.fx.api=app.Application(self.fx.db,"http://localhost",large_file_pilot=True)
        b=self.fx.call("large-files-append",chunk)
        self.assertEqual(a["received"],b["received"])
        self.fx.call("large-files-finish",{"job":job,"confirm":False},status=400)
        with patch("large_file_jobs.subprocess.Popen") as launcher:
            self.fx.call("large-files-finish",{"job":job,"confirm":True})
            launcher.assert_called_once()
        self.fx.call("large-files-discard",{"job":job,"confirm":True},status=400)
        jobs.worker(self.fx.api.large_jobs.root,job)
        state=self.fx.call("large-files")["jobs"][0]
        self.assertEqual(state["state"],"complete")
        self.assertEqual(state["result"]["rows"],1)
        self.assertEqual(self.fx.call("large-files",key=self.fx.outsider)["jobs"],[])
        self.fx.call("large-files-download",{"job":job,"format":"xlsx"},key=self.fx.outsider,status=403)
        raw=self.fx.call("large-files-download",{"job":job,"format":"xlsx"})
        wb=load_workbook(io.BytesIO(raw),read_only=True)
        try:self.assertEqual(list(wb.active.values),[("sku","qty"),("00042","12")])
        finally:wb.close()
        with contextlib.closing(store.connect(self.fx.db)) as db,db:
            store.revoke_key(db,"acme","owner")
        self.fx.call("large-files-download",{"job":job,"format":"sqlite"},status=403)
        with contextlib.closing(store.connect(self.fx.db)) as db,db:
            self.fx.owner=store.issue(db,"acme","owner",ttl_days=1)
        self.fx.call("large-files-discard",{"job":job,"confirm":True},key=self.fx.outsider,status=403)
        self.fx.call("large-files-discard",{"job":job,"confirm":True})
        self.assertEqual(self.fx.call("large-files")["jobs"],[])

    def test_job_count_and_invalid_file_size(self):
        self.fx.call("large-files-create",{"name":"too-big.csv","size":jobs.CAP+1},status=400)
        a,_=self.start();b,_=self.start()
        self.fx.call("large-files-create",{"name":"third.csv","size":12},status=400)
        self.fx.call("large-files-discard",{"job":a,"confirm":True})
        self.fx.call("large-files-discard",{"job":b,"confirm":True})

    def test_json_exact_text_and_output_for_reordered_fields(self):
        raw=b'[{"sku":"00042","qty":1.20,"active":true,"note":null},{"note":"hello","active":false,"qty":1e2,"sku":"00043"}]'
        job,chunk=self.start(raw,name="practice.json")
        self.fx.call("large-files-append",chunk)
        with patch("large_file_jobs.subprocess.Popen"):
            self.fx.call("large-files-finish",{"job":job,"confirm":True})
        jobs.worker(self.fx.api.large_jobs.root,job)
        state=self.fx.call("large-files")["jobs"][0]
        self.assertEqual(state["state"],"complete")
        self.assertTrue(state["result"]["json_exact"])
        self.fx.call("large-files-download",{"job":job,"format":"json"},key=self.fx.outsider,status=403)
        got=self.fx.call("large-files-download",{"job":job,"format":"json"})
        expected=[{"sku":"00042","qty":"1.20","active":"true","note":""},
                  {"sku":"00043","qty":"1e2","active":"false","note":"hello"}]
        self.assertEqual(got,expected)
        raw=self.fx.call("large-files-download",{"job":job,"format":"xlsx"})
        b=load_workbook(io.BytesIO(raw),read_only=True)
        try:self.assertEqual(list(b.active.values),[("sku","qty","active","note"),("00042","1.20","true",None),("00043","1e2","false","hello")])
        finally:b.close()

    def test_json_rejects_duplicate_nested_inconsistent_and_trailing(self):
        for raw in (b'[{"sku":"1","sku":"2"}]',b'[{"sku":{"nested":1}}]',
                    b'[{"sku":"1"},{"other":"2"}]',b'[{"sku":"1"},]',b'[{"sku":NaN}]',
                    b'[{"sku":"1"}] extra'):
            with self.subTest(raw=raw):
                job,chunk=self.start(raw,name="bad.json")
                self.fx.call("large-files-append",chunk)
                with patch("large_file_jobs.subprocess.Popen"):
                    self.fx.call("large-files-finish",{"job":job,"confirm":True})
                jobs.worker(self.fx.api.large_jobs.root,job)
                self.assertEqual(self.fx.call("large-files")["jobs"][0]["state"],"failed")
                self.fx.call("large-files-download",{"job":job,"format":"json"},status=400)
                self.fx.call("large-files-discard",{"job":job,"confirm":True})

    def test_malformed_conversion_never_downloadable(self):
        job,chunk=self.start(b"sku,qty\n00042\n")
        self.fx.call("large-files-append",chunk)
        with patch("large_file_jobs.subprocess.Popen"):
            self.fx.call("large-files-finish",{"job":job,"confirm":True})
        jobs.worker(self.fx.api.large_jobs.root,job)
        self.assertEqual(self.fx.call("large-files")["jobs"][0]["state"],"failed")
        self.fx.call("large-files-download",{"job":job,"format":"xlsx"},status=400)
        self.fx.call("large-files-discard",{"job":job,"confirm":True})


    def test_owner_quota_and_disk_admission(self):
        from types import SimpleNamespace
        with patch("large_file_jobs.shutil.disk_usage",return_value=SimpleNamespace(free=1)):
            self.fx.call("large-files-create",{"name":"practice.csv","size":jobs.CAP},status=400)
        self.assertEqual(self.fx.call("large-files")["jobs"],[])
        with patch("large_file_jobs.shutil.disk_usage",return_value=SimpleNamespace(free=100*1024**3)):
            a=self.fx.call("large-files-create",{"name":"big.csv","size":jobs.CAP})["id"]
            excess=jobs.OWNER_UPLOAD_QUOTA-jobs.CAP+1
            self.fx.call("large-files-create",{"name":"quota.csv","size":excess},status=400)
            b=self.fx.call("large-files-create",{"name":"outside.csv","size":excess},key=self.fx.outsider)["id"]
        self.assertEqual(len(self.fx.call("large-files")["jobs"]),1)
        self.fx.call("large-files-discard",{"job":b,"confirm":True},key=self.fx.outsider)
        self.fx.call("large-files-discard",{"job":a,"confirm":True})

    def test_cancel_upload_retry_and_owner_boundary(self):
        job,chunk=self.start()
        request={"job":job,"confirm":True}
        self.fx.call("large-files-cancel",request,key=self.fx.outsider,status=403)
        self.fx.call("large-files-cancel",{"job":job,"confirm":False},status=400)
        self.assertEqual(self.fx.call("large-files-cancel",request)["state"],"cancelled")
        self.fx.call("large-files-append",chunk,status=400)
        self.fx.call("large-files-retry",request,key=self.fx.outsider,status=403)
        self.assertEqual(self.fx.call("large-files-retry",request)["state"],"uploading")
        self.fx.call("large-files-append",chunk)
        with patch("large_file_jobs.subprocess.Popen"):
            self.fx.call("large-files-finish",request)
        self.assertEqual(self.fx.call("large-files-cancel",request)["state"],"cancelled")
        jobs.worker(self.fx.api.large_jobs.root,job)
        self.fx.call("large-files-download",{"job":job,"format":"xlsx"},status=400)
        with patch("large_file_jobs.subprocess.Popen") as spawn:
            self.assertEqual(self.fx.call("large-files-retry",request)["state"],"queued")
            spawn.assert_called_once()
        jobs.worker(self.fx.api.large_jobs.root,job)
        item=self.fx.call("large-files")["jobs"][0]
        self.assertEqual(item["state"],"complete")
        self.assertEqual(item["rows_processed"],1)
        receipt=item["result"]
        self.assertEqual(receipt["source_sha256"],chunk["digest"])
        self.assertTrue(receipt["sqlite_and_xlsx_exact"] and receipt["json_exact"])
        self.assertEqual(receipt["xlsx_sheets"],1)
        for fmt in ("xlsx","sqlite","json"):
            path=self.fx.api.large_jobs.directory(job)/"result"/("converted."+("sqlite3" if fmt=="sqlite" else fmt))
            self.assertEqual(receipt[fmt+"_sha256"],hashlib.sha256(path.read_bytes()).hexdigest())
        self.fx.call("large-files-retry",request,status=400)
        self.fx.call("large-files-cancel",request,status=400)

    def test_running_cancellation_and_retry_preserves_input(self):
        job,chunk=self.start()
        request={"job":job,"confirm":True}
        self.fx.call("large-files-append",chunk)
        with patch("large_file_jobs.subprocess.Popen"):
            self.fx.call("large-files-finish",request)
        def cancel_worker(source,destination,*,progress):
            progress("sqlite",1)
            latest=self.fx.call("large-files")["jobs"][0]
            self.assertEqual(latest["rows_processed"],1)
            self.assertEqual(self.fx.call("large-files-cancel",request)["state"],"cancelling")
            self.fx.call("large-files-discard",request,status=400)
            self.fx.call("large-files-retry",request,status=400)
            progress("xlsx",1)
            self.fail("Worker did not honor cancellation")
        with patch("large_file_jobs.run",side_effect=cancel_worker):
            jobs.worker(self.fx.api.large_jobs.root,job)
        latest=self.fx.call("large-files")["jobs"][0]
        self.assertEqual(latest["state"],"cancelled")
        self.assertTrue(latest["can_retry"])
        self.assertNotIn("result",latest)
        self.assertTrue((self.fx.api.large_jobs.directory(job)/"part-000.bin").is_file())
        self.fx.call("large-files-download",{"job":job,"format":"json"},status=400)
        with patch("large_file_jobs.subprocess.Popen"):
            self.fx.call("large-files-retry",request)
        jobs.worker(self.fx.api.large_jobs.root,job)
        self.assertEqual(self.fx.call("large-files")["jobs"][0]["state"],"complete")
