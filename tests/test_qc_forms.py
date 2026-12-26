"""Synthetic checks of the shared online/workbook form contract."""

import json
import unittest

from qc_portal import forms


def complete(kind="archive"):
    return {f["key"]: {"status": "pass"} for f in forms.catalog()[kind]["fields"]}


def defect(count=1):
    return {"status": "fail", "note": "合成缺项", "count": count}


class QualityForms(unittest.TestCase):
    def test_rule_index(self):
        catalogue = json.loads(json.dumps(forms.catalog()))
        self.assertEqual(set(catalogue), {"archive", "blood", "implant", "surgery",
                                         "critical", "running", "vte", "path"})
        fields = catalogue["archive"]["fields"]
        self.assertEqual([int(f["key"]) for f in fields], list(range(1, 81)))
        self.assertEqual(len({f["group"] for f in fields}), 7)
        self.assertEqual([int(f["key"]) for f in fields if f["kind"] == "heavy"],
                         [1, 2, 5, 6, 27, 31, 32, 46, 48, 52, 53, 56, 59, 63, 64, 65, 67, 74])
        self.assertIn("手术者术前24小时", fields[50]["text"])
        self.assertEqual(fields[41]["value"], 3)
        for item in catalogue.values():
            keys = [f["key"] for f in item["fields"]]
            self.assertEqual(len(keys), len(set(keys)))

    def test_grade_boundaries(self):
        for points, grade in [(0, "甲"), (15, "甲"), (16, "乙"), (30, "乙"), (31, "丙")]:
            with self.subTest(points=points):
                data = complete()
                if points:
                    data["3"] = defect(points)
                result = forms.validate("archive", data, final=True)
                self.assertEqual((result["deduction"], result["grade"]), (points, grade))
                self.assertEqual(forms.validate("archive", data, final=False)["grade"], "")

    def test_continue_after_severe_and_preserve_repeated_events(self):
        data = complete()
        data.update({"1": defect(), "56": defect(), "70": defect(2), "42": defect(2)})
        del data["80"]
        with self.assertRaisesRegex(ValueError, "80"):
            forms.validate("archive", data, final=True)
        draft = forms.validate("archive", data, final=False)
        self.assertFalse(draft["complete"])
        self.assertEqual(draft["grade"], "")
        data["80"] = {"status": "fail", "note": "合成说明"}
        self.assertFalse(forms.validate("archive", data, final=False)["complete"])
        with self.assertRaisesRegex(ValueError, "人工"):
            forms.validate("archive", data, final=True)
        data["80"]["count"] = 5
        result = forms.validate("archive", data, final=True)
        self.assertEqual(result["deduction"], 15)
        self.assertEqual(result["heavy"], [1, 56])
        self.assertEqual(result["grade"], "丙")
        self.assertEqual(len(result["issues"]), 5)
        self.assertTrue(result["complete"])
        self.assertEqual(forms.validate("archive", result["answers"], final=True), result)

    def test_reject_malformed_and_unreviewed_results(self):
        for key, bad in [
            ("1", defect(2)), ("12", defect(2)), ("3", defect(False)), ("4", defect(1.1)),
            ("42", defect(0)), ("42", defect(1000)), ("80", defect(6)), ("80", defect(-1)),
            ("8", {"status": "pending"}), ("3", {"status": "fail", "note": "  "}),
            ("1", {"status": "fail", "note": "\x00"}), ("1", {"note": "x" * 501, "status": "pass"}),
            ("1", {"status": "pass", "grade": "甲"}), ("81", defect()),
            ("1", []), ("1", {"status": {}}),
        ]:
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                forms.validate("archive", {**complete(), key: bad}, final=True)
        with self.assertRaises(ValueError):
            forms.validate("archive", {k: {"status": "na"} for k in complete()}, final=True)
        with self.assertRaises(ValueError):
            forms.validate("unknown", {}, final=False)
        self.assertFalse(forms.validate("archive", {**complete(), "3": {"status": "fail"}},
                                        final=False)["complete"])

    def test_specialties_do_not_assign_terminal_scores(self):
        for kind in forms.catalog().keys() - {"archive"}:
            with self.subTest(kind=kind):
                data = complete(kind)
                data["52" if kind == "surgery" else next(iter(data))] = defect()
                result = forms.validate(kind, data, final=True)
                self.assertEqual((result["grade"], result["deduction"], result["heavy"]), ("", 0, []))
                self.assertEqual(len(result["issues"]), 1)
                data[next(iter(data))] = {"status": "pending"}
                self.assertFalse(forms.validate(kind, data, final=False)["complete"])
                with self.assertRaises(ValueError):
                    forms.validate(kind, data, final=True)
