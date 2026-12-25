import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from persistent_memory import HEADERS, row_for, typed_cells, from_rows, plan_append, merge_missing, profile_rows, history
from journal import empty_journal

def sample():
    return {"entry_id":"synthetic-1","date":"2024-01-02","status":"tasted",
            "coffee":{"name":"=synthetic coffee","origin_country":"Example"},
            "ratings":{"acidity":4,"sweetness":None,"smoothness":3},
            "liking":"enjoyed","mood":{"before":"curious"}}

class PersistentTests(unittest.TestCase):
    def test_roundtrip_literal_and_null(self):
        e=sample()
        row=row_for(e)
        self.assertEqual(len(row),33)
        self.assertEqual(from_rows([HEADERS,row])["entries"],[e])
        self.assertEqual(typed_cells(row)[4],{"userEnteredValue":{"stringValue":"=synthetic coffee"}})
        self.assertEqual(typed_cells(row)[19],{})
    def test_conflict_and_dedupe(self):
        e=sample()
        journal=from_rows([HEADERS,row_for(e)])
        self.assertEqual(plan_append(journal,e),"duplicate")
        self.assertEqual(plan_append(journal,{**e,"liking":"different"}),"conflict")
        self.assertEqual(plan_append(journal,{**e,"entry_id":"other"}),"possible_duplicate")
        self.assertEqual(plan_append(journal,{**e,"entry_id":"other"},confirmed_distinct=True),"append")
    def test_legacy_merge_and_profile(self):
        old={"schema_version":"1.0.0","entries":[sample()]}
        merged, decisions=merge_missing(empty_journal(),old)
        self.assertEqual(decisions,[("synthetic-1","append")])
        again, decisions=merge_missing(merged,old)
        self.assertEqual(again,merged)
        self.assertEqual(decisions,[("synthetic-1","duplicate")])
        rows={r[0]:r[1:3] for r in profile_rows(merged)}
        self.assertEqual(rows["sweetness"],[None,0])
        self.assertEqual(rows["smoothness"],[3,1])
    def test_history_tasted_only(self):
        e=sample()
        ordered={**e,"entry_id":"order-2","status":"ordered"}
        journal=from_rows([HEADERS,row_for(e),row_for(ordered)])
        self.assertEqual(history(journal,mood="curious"),[e])
        self.assertEqual(dict((r[0],r[1]) for r in profile_rows(journal))["tasted_entries"],1)
    def test_index_mismatch_and_duplicate_rows(self):
        row=row_for(sample())
        bad=row[:]
        bad[4]="wrong"
        with self.assertRaises(ValueError):from_rows([HEADERS,bad])
        with self.assertRaises(ValueError):from_rows([HEADERS,row,row])

if __name__=="__main__": unittest.main()
