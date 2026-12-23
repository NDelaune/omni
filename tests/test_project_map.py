"""Regression tests for the source directory; no private data or file renames."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts import update_project_map as mp

ROOT = Path(__file__).resolve().parent.parent


class StableNumbering(unittest.TestCase):
    def base(self):
        return {"schema":1,"next_id":1,"files":[]}

    def test_new_files_get_later_labels_even_if_they_sort_earlier(self):
        old=mp.reconcile(self.base(),[mp.MAP,mp.INDEX,"zz.py"])
        ids={r["path"]:r["id"] for r in old["files"]}
        new=mp.reconcile(old,[mp.MAP,mp.INDEX,"zz.py","aa.py"])
        changed={r["path"]:r["id"] for r in new["files"]}
        self.assertEqual({p:changed[p] for p in ids},ids)
        self.assertEqual(changed["aa.py"],old["next_id"])

    def test_removal_reserves_label_and_reintroduced_same_path_recovers_it(self):
        old=mp.reconcile(self.base(),["old.py"])
        new=mp.reconcile(old,["new.py"])
        self.assertEqual([(r["id"],r["active"]) for r in new["files"]],[(1,False),(2,True)])
        restored=mp.reconcile(new,["old.py","new.py"])
        self.assertEqual([(r["path"],r["id"],r["active"]) for r in restored["files"]],
                         [("old.py",1,True),("new.py",2,True)])

    def test_duplicate_numbers_and_unsafe_paths_are_rejected(self):
        old=mp.reconcile(self.base(),["a.py","b.py"])
        old["files"][1]["id"]=old["files"][0]["id"]
        with self.assertRaises(ValueError): mp.validate_index(old)
        for path in ("../private","/absolute","a/../b","a//b","a\\b"):
            with self.subTest(path=path), self.assertRaises(ValueError): mp.valid_path(path)

    def test_project_map_and_machine_index_agree_with_checkout_or_release(self):
        index=json.loads((ROOT/mp.INDEX).read_text(encoding="utf-8"))
        mp.validate_index(index)
        self.assertEqual((ROOT/mp.MAP).read_text(encoding="utf-8"),mp.markdown(index))
        self.assertEqual(index["files"][0]["path"],mp.MAP)
        self.assertEqual(index["files"][0]["id"],1)
        subprocess.run([sys.executable,str(ROOT/"scripts/update_project_map.py"),"--check"],check=True,cwd=ROOT,
                       capture_output=True,text=True,timeout=12)

if __name__=="__main__":
    unittest.main()
