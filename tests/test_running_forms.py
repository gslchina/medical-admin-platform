"""Synthetic running-chart checks, independent of the collaboration portal's older version."""
import unittest

from qc_portal import forms


def complete(status="pass"):
    return {f["key"]: {"status": status} for f in forms.running_form()["fields"]}


class RunningFormTests(unittest.TestCase):
    def test_catalogue_reuses_original_rules_and_separates_deadlines(self):
        form = forms.running_form()
        self.assertTrue(form["running80"])
        archive = forms.catalog()["archive"]
        self.assertIn(archive["basis"], form["basis"])
        rules, deadlines = form["fields"][:80], form["fields"][80:]
        self.assertEqual([{k: v for k, v in f.items() if k != "choices"} for f in rules],
                         archive["fields"])
        self.assertEqual([f["key"] for f in deadlines], [f"t{i:02d}" for i in range(1, 28)])
        choices = {"pass", "na", "due", "fail", "pending"}
        for rule in rules:
            self.assertEqual(set(rule["choices"]), choices)
        for field in deadlines:
            self.assertEqual(field["kind"], "deadline")
            self.assertEqual(set(field["choices"]), choices | {"late", "missing"})
            self.assertTrue(field["source"] and field["text"] and field["refs"])
            self.assertLessEqual(set(field["refs"]), {f["key"] for f in rules})
        self.assertEqual(deadlines[2]["refs"], ["31"])
        self.assertEqual(deadlines[9]["refs"], ["44"])
        self.assertEqual(deadlines[10]["refs"], ["45"])
        self.assertIn("10 分钟", deadlines[15]["text"])
        self.assertIn("24 小时", deadlines[16]["text"])
        self.assertIn("24 小时", deadlines[18]["text"])

    def test_previous_forms_keep_their_contract(self):
        old = forms.catalog()["running"]
        self.assertEqual(len(old["fields"]), 6)
        data = {f["key"]: {"status": "pass"} for f in old["fields"]}
        self.assertTrue(forms.validate("running", data, final=True)["complete"])
        with self.assertRaises(ValueError):
            forms.validate_running(data, final=False)
        with self.assertRaises(ValueError):
            forms.validate("archive", {"74": {"status": "due"}}, final=False)
        with self.assertRaises(ValueError):
            forms.validate("running", complete(), final=True)

    def test_missing_row_and_unverified_block_submission_but_not_future_events(self):
        data = complete()
        data["74"] = {"status": "due", "note": "仍在院"}
        data["t26"] = {"status": "due"}
        data["t27"] = {"status": "na"}
        result = forms.validate_running(data, final=True)
        self.assertTrue(result["complete"])
        self.assertEqual(result["answers"]["t26"]["status"], "due")
        self.assertEqual(result["answers"]["74"]["note"], "仍在院")
        self.assertEqual((result["grade"], result["deduction"], result["heavy"], result["issues"]),
                         ("", 0, [], []))
        for key in ("31", "t03"):
            with self.subTest(key=key):
                partial = data.copy()
                del partial[key]
                self.assertFalse(forms.validate_running(partial, final=False)["complete"])
                with self.assertRaises(ValueError):
                    forms.validate_running(partial, final=True)
                partial[key] = {"status": "pending", "note": "暂时调不出原件"}
                with self.assertRaises(ValueError):
                    forms.validate_running(partial, final=True)
        for status in ("na", "due"):
            with self.assertRaises(ValueError):
                forms.validate_running(complete(status), final=True)

    def test_only_confirmed_rule_scores_and_linked_evidence_is_not_a_second_issue(self):
        data = complete()
        data["7"] = {"status": "fail", "note": "两份重要记录迟写", "count": 2}
        data["t01"] = {"status": "late", "note": "首次病程晚一小时", "link": "7"}
        data["t02"] = {"status": "late", "note": "入院记录晚两小时", "link": "7"}
        data["31"] = {"status": "fail", "note": "缺首次查房记录"}
        data["t03"] = {"status": "missing", "note": "已超过四十八小时", "link": "31"}
        data["80"] = {"status": "fail", "count": 3, "note": "人工酌定"}
        result = forms.validate_running(data, final=True)
        self.assertEqual((result["grade"], result["deduction"], result["heavy"]), ("", 13, [31]))
        self.assertEqual(len(result["issues"]), 3)
        self.assertIn("两份重要记录迟写", result["issues"][0])
        self.assertIn("首次病程晚一小时", result["issues"][0])
        self.assertIn("入院记录晚两小时", result["issues"][0])
        self.assertIn("已超过四十八小时", result["issues"][1])
        self.assertEqual(result["answers"]["t03"]["link"], "31")
        self.assertEqual(forms.validate_running(result["answers"], final=True), result)

    def test_standalone_timing_findings_need_evidence_without_implied_points(self):
        for status in ("late", "missing", "fail"):
            with self.subTest(status=status):
                data = complete()
                data["t18"] = {"status": status, "note": "   "}
                self.assertFalse(forms.validate_running(data, final=False)["complete"])
                with self.assertRaises(ValueError):
                    forms.validate_running(data, final=True)
                data["t18"]["note"] = "合成危急值记录"
                result = forms.validate_running(data, final=True)
                self.assertEqual((result["deduction"], result["heavy"], result["grade"]), (0, [], ""))
                self.assertEqual(len(result["issues"]), 1)
                self.assertIn("合成危急值记录", result["issues"][0])

    def test_invalid_status_reference_quantity_and_time_data_are_rejected(self):
        data = complete()
        data["8"] = {"status": "fail", "note": "另一份记录逾期"}
        for key, raw in (
            ("31", {"status": "late", "note": "迟写"}),
            ("31", {"status": "fail", "note": "缺记录", "link": "8"}),
            ("31", {"status": "due", "count": 2}),
            ("t03", {"status": "missing", "note": "缺记录", "link": "8"}),
            ("t03", {"status": "missing", "note": "原条款合格", "link": "31"}),
            ("t03", {"status": "missing", "note": "类型错误", "link": ["31"]}),
            ("t04", {"status": "pass", "link": "8"}),
            ("t04", {"status": "late", "count": 1, "note": "迟写"}),
            ("t04", {"status": "pass", "actual": "2026-12-24T12:00"}),
            ("t04", {"status": []}),
            ("t27", {"status": "pending", "note": "X" * 501}),
            ("t28", {"status": "pass"}),
        ):
            with self.subTest(key=key, raw=raw), self.assertRaises(ValueError):
                forms.validate_running({**data, key: raw}, final=False)
        with self.assertRaises(ValueError):
            forms.validate_running([], final=False)
