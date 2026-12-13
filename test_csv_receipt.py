import csv
import io
import json
import random
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

from csv_receipt import compare, InvalidExport, readable, main


class ReceiptTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.a = Path(temp.name, "a.csv")
        self.b = Path(temp.name, "b.csv")

    def case(self, a, b=None, keys=None, **kw):
        self.a.write_bytes(a.encode("utf-8"))
        self.b.write_bytes((b if b is not None else a).encode("utf-8"))
        return compare(self.a, self.b, keys or ["id"], **kw)

    def test_sample(self):
        f = Path(__file__).parent / "examples"
        d = compare(f / "before.csv", f / "after.csv", ["invoice", "line"])
        self.assertEqual(d["cells"], {"changed": 2, "cleared": 1})
        self.assertEqual(d["rows"], dict(before=4, after=4, removed=1, added=1, changed=2,
                                         unchanged=1, shared_reordered=False))
        self.assertEqual(d["sample_lines"]["removed"], [4])
        self.assertEqual(d["sample_lines"]["added"], [5])
        self.assertEqual([c["column"] for c in d["columns"]["changes"]], [3, 5])

    def test_header_only(self):
        self.assertFalse(self.case("id,value\n")["different"])

    def test_crlf_bom_quoting_and_blank_lines(self):
        d = self.case('\ufeffid,name\r\n\r\n"1","Yes, ""sir"""\r\n',
                      'id,name\n1,"Yes, ""sir"""\n')
        self.assertFalse(d["different"])
        self.assertEqual(d["ignored_blank_lines"], {"before": 1, "after": 0})

    def test_multiline_start_locations(self):
        d = self.case('id,v\n1,"A\nB"\n\n2,Z\n', 'id,v\n1,"A\nB"\n2,Y\n')
        self.assertEqual(d["sample_lines"]["changed"],
                         [{"before_line": 5, "after_line": 4, "before_columns": [2]}])

    def test_no_implicit_trimming_or_type_casts(self):
        d = self.case("id,value\nA,001\nB,1.0\nC, \nD, \n", "id,value\nA,1\nB,1\nC,\nD,  \n")
        self.assertEqual(d["cells"], {"changed": 4, "cleared": 1})

    def test_leading_zero_in_key_is_significant(self):
        d = self.case("id,x\n01,a\n", "id,x\n1,a\n")
        self.assertEqual((d["rows"]["removed"], d["rows"]["added"]), (1, 1))

    def test_delimiters(self):
        for sep in (";", "|", "\t", ","):
            with self.subTest(sep=sep):
                self.assertFalse(self.case(f"id{sep}v\nA{sep}B", sep=sep)["different"])

    def test_same_number_of_rows_but_different_order(self):
        d = self.case("id\nA\nB\n", "id\nB\nA\n")
        self.assertTrue(d["rows"]["shared_reordered"])
        self.assertEqual(d["rows"]["unchanged"], 2)
        self.assertTrue(d["different"])

    def test_column_reorder_only(self):
        d = self.case("id,x\nA,1\n", "x,id\n1,A\n")
        self.assertTrue(d["columns"]["shared_reordered"])
        self.assertEqual(d["rows"]["unchanged"], 1)
        self.assertEqual(d["cells"]["changed"], 0)

    def test_added_and_dropped_columns(self):
        d = self.case("id,x,y\nA,X,1\n", "id,y,z\nA,2,Y\n", show_headers=True)
        c = d["columns"]
        self.assertEqual(c["removed"], [{"name": "x", "column": 2}])
        self.assertEqual(c["added"], [{"name": "z", "column": 3}])
        self.assertFalse(c["shared_reordered"])
        self.assertEqual(c["changes"][0]["after_column"], 2)
        self.assertEqual(d["cells"]["changed"], 1)

    def test_absent_empty_repeated_and_wrong_width(self):
        for s in ["", "id,\n", "id,id\n", "id,v\nI\n", "id\nI,2\n",
                  "id,v\n,2\n", "id,v\n  ,3\n", "id\nX\nX\n", 'id,v\n1,"unclosed\n', "other\n"]:
            with self.subTest(s=s), self.assertRaises(InvalidExport):
                self.case(s)

    def test_invalid_key_list_and_limits(self):
        for kw in [dict(keys=["id", "id"]), dict(examples=-1), dict(examples=51), dict(sep="!")]:
            with self.subTest(kw=kw), self.assertRaises(InvalidExport):
                self.case("id", **kw)

    def test_blank_component(self):
        with self.assertRaises(InvalidExport):
            self.case("id,line\nX,\n", keys=["id","line"])

    def test_no_echo_of_values_or_headers(self):
        d = self.case("id,private_header\nQ9K,secret1\n", "id,private_header\nQ9K,secret2\n")
        for word in ("Q9K", "secret1", "secret2", "private_header"):
            self.assertNotIn(word, json.dumps(d) + readable(d))
        with self.assertRaises(InvalidExport) as err:
            self.case("id\nCustomer42\nCustomer42\n")
        self.assertNotIn("Customer42", str(err.exception))

    def test_examples_and_order_preserved_with_new_keys(self):
        d = self.case("id,v\n4,A\n1,B\n7,C\n", "id,v\n3,Z\n4,B\n9,Y\n7,D\n", examples=0)
        self.assertFalse(any(d["sample_lines"].values()))
        self.assertFalse(d["rows"]["shared_reordered"])
        self.assertEqual(d["rows"]["changed"], 2)

    def test_exit_codes_and_no_file_modifications(self):
        self.case("id\n1\n", "id\n2\n")
        values = [file.read_bytes() for file in (self.a,self.b)]
        cmd = [str(self.a), str(self.b), "--key", "id"]
        with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(main(cmd + ["--json"]), 0)
            self.assertEqual(json.loads(stdout.getvalue())["rows"]["added"], 1)
            self.assertEqual(main(cmd + ["--fail-on-change"]), 1)
            self.assertEqual(main([str(self.a),str(self.a),"--key","id","--fail-on-change"]), 0)
            self.assertEqual(main(cmd + ["--key", "missing"]), 2)
        self.assertIn("missing", stderr.getvalue())
        self.assertEqual([file.read_bytes() for file in (self.a,self.b)], values)

    def test_encoding_and_missing_file(self):
        self.a.write_bytes(b"id\n\xff")
        with self.assertRaisesRegex(InvalidExport,"UTF-8"):
            compare(self.a, self.b, ["id"])
        with self.assertRaisesRegex(InvalidExport,"could not be opened"):
            compare(self.b, self.a, ["id"])

    def test_randomized_against_key_sets(self):
        rng = random.Random(911)
        for _ in range(120):
            pair = []
            for file in (self.a, self.b):
                fields = rng.sample(["id","s","n"], 3)
                sample = {k: {"id":str(k), "s":rng.choice(["", "α,β", "h\ni", '"']),
                              "n":rng.choice(["000","", "   "])}
                          for k in rng.sample(range(25), rng.randrange(26))}
                with file.open("w",encoding="utf-8",newline="") as f:
                    writer = csv.DictWriter(f, fields)
                    writer.writeheader()
                    writer.writerows(sample.values())
                pair.append(sample)
            a,b = pair
            d = compare(self.a, self.b, ["id"])
            same_keys = a.keys() & b.keys()
            self.assertEqual(d["rows"]["removed"], len(a.keys()-b.keys()))
            self.assertEqual(d["rows"]["added"], len(b.keys()-a.keys()))
            self.assertEqual(d["rows"]["changed"], sum(a[k]!=b[k] for k in same_keys))
            self.assertEqual(d["cells"]["changed"],
                             sum(a[k][v]!=b[k][v] for k in same_keys for v in ["s","n"]))
            self.assertEqual(d["rows"]["shared_reordered"], [k for k in a if k in b]!=[k for k in b if k in a])


if __name__ == "__main__":
    unittest.main()
