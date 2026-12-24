"""Bounded 500 MiB engine, sheet splitting, progress, and refusal tests."""
import csv
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

from openpyxl import load_workbook
from scripts import large_file_pilot as pilot


class Cancelled(RuntimeError):
    pass


class LargeEngine500(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)

    def csv(self,rows=7):
        p=self.root/"synthetic.csv"
        with p.open("w",encoding="utf-8",newline="") as out:
            writer=csv.writer(out,lineterminator="\n")
            writer.writerow(["sku","qty"])
            writer.writerows((f"{i:05d}", "=2+3" if i==2 else str(i)) for i in range(rows))
        return p

    def assert_no_result(self,job):
        for name in ("RESULT.json","converted.xlsx","converted.sqlite3","converted.json"):
            self.assertFalse((job/name).exists(),name)

    def test_split_headers_literal_text_progress_and_all_formats(self):
        source=self.csv()
        expected=[(f"{i:05d}", "=2+3" if i==2 else str(i)) for i in range(7)]
        calls=[]
        job=self.root/"job"
        with patch.object(pilot,"ROWS_PER_SHEET",3),patch.object(pilot,"BATCH",2):
            result=pilot.run(source,job,progress=lambda phase,rows:calls.append((phase,rows)))
        self.assertEqual(result["xlsx_sheets"],3)
        self.assertEqual(result["rows"],7)
        self.assertTrue(result["sqlite_and_xlsx_exact"] and result["json_exact"])
        self.assertEqual(result["source_sha256"],hashlib.sha256(source.read_bytes()).hexdigest())
        with closing(sqlite3.connect(job/"converted.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT * FROM dataset ORDER BY rowid").fetchall(),expected)
        with (job/"converted.json").open(encoding="utf-8") as f:
            self.assertEqual(json.load(f),[dict(zip(["sku","qty"],r)) for r in expected])
        wb=load_workbook(job/"converted.xlsx",read_only=True,data_only=False)
        try:
            actual=[]
            self.assertEqual(len(wb.worksheets),3)
            for sheet_idx,sheet in enumerate(wb.worksheets):
                rows=list(sheet.iter_rows())
                self.assertEqual(tuple(c.value for c in rows[0]),("sku","qty"))
                self.assertEqual(len(rows)-1,[3,3,1][sheet_idx])
                actual.extend(tuple(c.value for c in r) for r in rows[1:])
                self.assertTrue(all(c.data_type!="f" for r in rows for c in r))
            self.assertEqual(actual,expected)
        finally:
            wb.close()
        self.assertEqual(calls[0],("staging",0))
        self.assertEqual(calls[-1],("publishing",7))
        for phase in ("sqlite","xlsx","xlsx_verify","json","json_verify"):
            n=[row for stage,row in calls if stage==phase]
            self.assertEqual(n[0],0,phase)
            self.assertEqual(n[-1],7,phase)
            self.assertTrue(all(0<=b-a<=2 for a,b in zip(n,n[1:])),phase)

    def test_cancellation_propagates_and_no_partial_outputs(self):
        source=self.csv(10)
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        for phase in ("staging","sqlite","xlsx","xlsx_verify","json","json_verify","source_verify","publishing"):
            with self.subTest(phase=phase):
                job=self.root/f"cancel-{phase}"
                def stop(stage,rows):
                    if stage==phase and (rows>=2 or phase=="staging"):
                        raise Cancelled("user canceled")
                with patch.object(pilot,"BATCH",2),self.assertRaisesRegex(Cancelled,"user canceled"):
                    pilot.run(source,job,progress=stop)
                self.assert_no_result(job)
                self.assertEqual(list(job.iterdir()),[])
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),digest)

    def test_row_cell_xml_and_output_limits_remain_bounded(self):
        source=self.csv(7)
        for bound,value in (("MAX_ROWS",6),("MAX_CELLS",13),("XLSX_XML_CAP",100),("XLSX_CAP",100),("JSON_CAP",20)):
            with self.subTest(bound=bound):
                job=self.root/bound
                with patch.object(pilot,bound,value),self.assertRaises(ValueError):
                    pilot.run(source,job)
                self.assert_no_result(job)

    def test_oversize_declared_actual_input_refused_before_job(self):
        source=self.root/"too-big.csv"
        # A sparse/truncated logical boundary is sufficient to prove early byte refusal.
        with source.open("wb") as f:f.truncate(pilot.CAP+1)
        job=self.root/"too-big"
        with self.assertRaisesRegex(ValueError,"byte limit"):
            pilot.run(source,job)
        self.assertFalse(job.exists())

    @unittest.skipUnless(os.environ.get("OMNI_RUN_ACTUAL_SHEET_LIMIT")=="1",
                         "Slow actual Excel boundary acceptance; opt in with OMNI_RUN_ACTUAL_SHEET_LIMIT=1")
    def test_actual_excel_sheet_boundary_independent_readback(self):
        source=self.root/"synthetic-million.csv"
        rows=pilot.ROWS_PER_SHEET+1
        self.assertEqual(pilot.ROWS_PER_SHEET,1_048_575)
        with source.open("w",encoding="utf-8",newline="") as out:
            out.write("sku\n")
            for i in range(rows):out.write(f"{i:08d}\n")
        job=self.root/"actual-limit"
        result=pilot.run(source,job)
        self.assertEqual(result["rows"],rows)
        self.assertEqual(result["xlsx_sheets"],2)
        book=load_workbook(job/"converted.xlsx",read_only=True)
        try:
            self.assertEqual(len(book.worksheets),2)
            seen=0
            for sheet,expected_size in zip(book.worksheets,(1_048_575,1),strict=True):
                it=sheet.values
                self.assertEqual(next(it),("sku",))
                count=0
                for value, in it:
                    if value!=f"{seen:08d}":self.fail(f"Workbook mismatch at row {seen}")
                    count+=1;seen+=1
                self.assertEqual(count,expected_size)
            self.assertEqual(seen,rows)
        finally:
            book.close()
        with closing(sqlite3.connect(job/"converted.sqlite3")) as db:
            seen=0
            for (value,) in db.execute("SELECT sku FROM dataset ORDER BY rowid"):
                if value!=f"{seen:08d}":self.fail(f"SQLite mismatch at row {seen}")
                seen+=1
            self.assertEqual(seen,rows)
        with (job/"converted.json").open(encoding="utf-8") as f:
            self.assertEqual(f.readline(),"[\n")
            seen=0
            for line in f:
                if line=="]\n":break
                row=json.loads(line.rstrip("\n,"))
                if row!={"sku":f"{seen:08d}"}:self.fail(f"JSON mismatch at row {seen}")
                seen+=1
            self.assertEqual(seen,rows)
            self.assertEqual(line,"]\n")
            self.assertEqual(f.read(),"")

    def test_normalized_flat_json_split(self):
        source=self.root/"input.json"
        source.write_text('[{"id":"00001","qty":1.20,"active":true,"memo":null},'
                          '{"memo":"x","active":false,"qty":1e2,"id":"00002"}]',encoding="utf-8")
        job=self.root/"json-job"
        with patch.object(pilot,"ROWS_PER_SHEET",1):
            result=pilot.run(source,job)
        self.assertEqual(result["xlsx_sheets"],2)
        self.assertEqual(json.loads((job/"converted.json").read_text(encoding="utf-8")),
            [{"id":"00001","qty":"1.20","active":"true","memo":""},
             {"id":"00002","qty":"1e2","active":"false","memo":"x"}])


if __name__=="__main__":
    unittest.main()
