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

    def start(self,raw=b"sku,qty\n00042,12\n"):
        job=self.fx.call("large-files-create",{"name":"practice.csv","size":len(raw)})["id"]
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

    def test_malformed_conversion_never_downloadable(self):
        job,chunk=self.start(b"sku,qty\n00042\n")
        self.fx.call("large-files-append",chunk)
        with patch("large_file_jobs.subprocess.Popen"):
            self.fx.call("large-files-finish",{"job":job,"confirm":True})
        jobs.worker(self.fx.api.large_jobs.root,job)
        self.assertEqual(self.fx.call("large-files")["jobs"][0]["state"],"failed")
        self.fx.call("large-files-download",{"job":job,"format":"xlsx"},status=400)
        self.fx.call("large-files-discard",{"job":job,"confirm":True})
