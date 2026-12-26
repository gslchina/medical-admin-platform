"""Acceptance tests with isolated synthetic rosters, principals and SQLite files."""
import json
import secrets
import sqlite3
import tempfile
import threading
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from qc_portal import auth, db, forms, workflow


MONTH = "2026-12"
DEPT = "模拟一科"
OTHER = "模拟二科"


def roster(n):
    return [dict(ref=f"QC-{i:04}", event="第一次", dept=DEPT if i < 2 else OTHER)
            for i in range(n)]


def answers(kind="blood", issue=False):
    result = {f["key"]: {"status": "pass"} for f in forms.catalog()[kind]["fields"]}
    if issue:
        result[next(iter(result))] = dict(status="fail", note="模拟缺项，请核对")
    return result


class Lifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.source = Path(folder.name) / "fixture.sqlite3"
        db.initialize(cls.source)
        with closing(db.connect(cls.source)) as conn:
            accounts = auth.Accounts()
            password = secrets.token_urlsafe()
            auth.bootstrap(conn, "manager", "模拟医务科", password)
            office, token = accounts.handle(conn, "", "", "login",
                                             dict(username="manager", password=password), None)
            cls.manager = office["user"]

            def create(name, department=""):
                body = dict(username=name, name=name, password=secrets.token_urlsafe(),
                            dept=department, role="department" if department else "inspector")
                user, _ = accounts.handle(conn, token, office["csrf"], "create_user", body, None)
                return user

            cls.a, cls.b, cls.c = (create(n) for n in ("qc_a", "qc_b", "qc_c"))
            cls.one, cls.two = create("dept_one", DEPT), create("dept_two", OTHER)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "portal.sqlite3"
        db.snapshot(self.source, self.path)
        self.con = db.connect(self.path)
        self.addCleanup(self.con.close)
        self.ids = [u["id"] for u in (self.a, self.b, self.c)]

    def call(self, user, action, **body):
        return workflow.handle(self.con, user, action, body)

    def list_for(self, user, month=MONTH):
        return self.call(user, "list", month=month)

    def task(self, **changes):
        return dict(dict(month=MONTH, due="2026-12-29", source="合成名单", basis="合成依据",
                         kind="blood", mode="monthly", method="fixed", inspectors=self.ids,
                         rate="25", rows=roster(1)), **changes)

    def plan(self, **changes):
        body = self.task(**changes)
        preview = self.call(self.manager, "preview", **body)
        body.update(seed=preview["settings"]["seed"], fingerprint=preview["fingerprint"])
        return body, preview

    def publish(self, **changes):
        body, preview = self.plan(**changes)
        self.call(self.manager, "publish", **body)
        return preview

    def test_specialty_preserves_both_record_stages_without_grading(self):
        rows = roster(2)
        rows[0]['stage'], rows[1]['stage'] = '运行', '终末'
        self.publish(kind='blood', rows=rows)
        items = self.list_for(self.a)['rows']
        self.assertEqual({r['stage'] for r in items}, {'运行', '归档'})
        for item in items:
            self.call(self.a, 'accept', id=item['id'], revision=1)
            self.call(self.a, 'submit', id=item['id'], revision=2, answers=answers())
            detail = self.call(self.manager, 'detail', id=item['id'])
            self.assertEqual(detail['stage'], item['stage'])
            self.assertEqual(detail['grade'], '')
        for kind, stage in [('running', '归档'), ('archive', '运行'), ('vte', '任意')]:
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, '病历阶段'):
                self.plan(kind=kind, rows=[dict(rows[0], stage=stage)])

    def test_all_eight_projects_sample_units_and_extra_work(self):
        full = {"blood", "implant", "surgery"}
        sampled = {"archive", "critical", "running", "path", "vte"}
        self.assertEqual(set(forms.catalog()), full | sampled)
        rows = roster(5)
        rows.append({**rows[0], "event": "第二次"})
        for kind in sorted(full | sampled):
            with self.subTest(kind=kind):
                p = self.publish(kind=kind, rows=rows)
                self.assertEqual(p["population"], 5)
                self.assertEqual(p["selected"], 5 if kind in full else 2)
                self.assertEqual(p["rows"][0].get("inspector"), p["rows"][-1].get("inspector"))
                if kind in full:
                    self.assertTrue(all("inspector" in r for r in p["rows"]))
                with self.assertRaises((ValueError, RuntimeError)):
                    self.publish(kind=kind, rows=rows)
        extra = self.publish(mode="special", kind="critical", rows=rows, unit="event",
                             sample=True, count=3)
        self.assertEqual((extra["population"], extra["selected"]), (6, 3))
        tasks = self.list_for(self.manager)["tasks"]
        self.assertEqual(Counter(t["mode"] for t in tasks), {"monthly": 8, "special": 1})
        visible = self.list_for(self.a)
        self.assertNotIn("tasks", visible)
        self.assertNotIn("presets", visible)
        self.assertFalse(any(r["state"] == "excluded" for r in visible["rows"]))
        self.assertEqual(self.list_for(self.b)["rows"], [])

    def test_preview_confirmation_zero_month_and_invalid_rosters(self):
        with self.assertRaises(ValueError):
            self.plan(rows=[])
        with self.assertRaises(ValueError):
            self.plan(mode="special", zero=True, rows=[])
        with self.assertRaises(ValueError):
            self.plan(kind="vte", basis="")
        with self.assertRaises(ValueError):
            self.plan(kind="running", rate="0")
        with self.assertRaises(ValueError):
            self.plan(rows=roster(1) * 2)
        self.publish(kind="surgery", rows=[], zero=True)
        self.assertEqual(self.list_for(self.manager)["tasks"][0]["selected"], 0)
        self.assertFalse(self.list_for(self.manager)["rows"])
        body, preview = self.plan(kind="critical", rows=roster(8))
        self.assertEqual(preview, self.call(self.manager, "preview", **body))
        body["rows"][0]["dept"] = "更改后的科室"
        with self.assertRaises(RuntimeError):
            self.call(self.manager, "publish", **body)
        self.assertEqual(len(self.list_for(self.manager)["tasks"]), 1)

    def test_publish_replay_and_atomic_acceptance(self):
        for mode in ('direct','special'):
            data,_=self.plan(mode=mode,rows=roster(2))
            self.call(self.manager,'publish',**data)
            with self.assertRaises(RuntimeError):
                self.call(self.manager,'publish',**data)
        rows=self.list_for(self.a)['rows']
        keys=[dict(id=r['id'],revision=r['revision']) for r in rows]
        self.assertEqual(len(keys),2)
        with self.assertRaises(RuntimeError):
            self.call(self.a,'accept_batch',items=[keys[0],dict(keys[1],revision=99)])
        self.assertTrue(all(r['state']=='assigned' for r in self.list_for(self.a)['rows']))
        self.call(self.a,'accept_batch',items=keys)
        self.assertTrue(all(r['state']=='accepted' for r in self.list_for(self.a)['rows']))

    def test_daily_snapshot_and_safe_restore(self):
        from qc_portal.__main__ import restore
        self.publish()
        day=db.daily(self.path)
        copy=self.path.parent/'qc-snapshots'/(day+'.sqlite3')
        image=copy.read_bytes()
        self.publish(mode='special')
        self.assertEqual(db.daily(self.path),day)
        self.assertEqual(copy.read_bytes(),image)
        directory=self.path.parent/'restored'
        password=secrets.token_urlsafe()
        account=restore(copy,directory,password)
        with closing(db.connect(directory/db.FILE)) as restored:
            self.assertEqual(restored.execute('SELECT COUNT(*) FROM cases').fetchone()[0],1)
            self.assertEqual(restored.execute('SELECT COUNT(*) FROM users WHERE active=1').fetchone()[0],1)
            data,_=auth.Accounts().handle(restored,'','','login',dict(username=account,password=password),None)
            self.assertEqual(data['user']['role'],'office')
        with self.assertRaises(ValueError):
            restore(copy,directory,password)
        self.assertEqual(len(self.list_for(self.manager)['rows']),2)

    def test_rotation_fixed_balance_and_mixed_routing_with_saved_preset(self):
        demo = roster(8)
        fixed = {DEPT: self.c["id"]}
        preset = dict(name="本月分工", method="mixed", inspectors=self.ids, fixed=fixed)
        self.call(self.manager, "preset", **preset)
        self.assertEqual(self.list_for(self.manager)["presets"][0]["data"]["fixed"], fixed)
        with self.assertRaises(ValueError):
            self.call(self.manager, "preset", **preset)
        with self.assertRaises(PermissionError):
            self.call(self.a, "preset", **preset)
        _, pinned = self.plan(rows=demo, fixed=fixed)
        self.assertEqual([r["inspector"] for r in pinned["rows"]],
                         [self.c["id"]] * 2 + [self.a["id"]] * 6)
        for method in ("balance", "mixed"):
            _, plan = self.plan(rows=demo, method=method, fixed=fixed)
            self.assertEqual(sorted(w["count"] for w in plan["workers"]), [2, 3, 3])
            if method == "mixed":
                self.assertTrue(all(r["inspector"] == self.c["id"] for r in plan["rows"][:2]))
        _, dec = self.plan(rows=demo, method="rotate")
        _, jan = self.plan(rows=demo, method="rotate", month="2027-01", due="2027-01-28")
        december = [r["inspector"] for r in dec["rows"]]
        january = [r["inspector"] for r in jan["rows"]]
        self.assertEqual(set(december[:3]), set(self.ids))
        self.assertEqual(december[1:], january[:-1])
        moved = [demo[0], {**demo[0], "event": "转科后", "dept": OTHER}]
        with self.assertRaises(ValueError):
            self.plan(rows=moved, method="mixed", fixed={**fixed, OTHER: self.b["id"]})

    def test_inspector_assignment_boundaries_and_account_changes(self):
        self.publish()
        item = self.list_for(self.a)["rows"][0]
        key = {"id": item["id"], "revision": item["revision"]}
        self.assertEqual(self.list_for(self.a, "2027-01")["other"][0]["id"], item["id"])
        self.assertEqual(self.list_for(self.one)["rows"], [])
        for outsider in (self.b, self.one, self.two, {**self.b, "role": "office"}):
            for action in ("detail", "accept", "submit", "audit", "review", "publish"):
                with self.subTest(action=action, principal=outsider["id"]):
                    with self.assertRaises(PermissionError):
                        self.call(outsider, action, **key)
        with self.assertRaises(PermissionError):
            self.call(self.manager, "accept", **key)
        with self.assertRaises(RuntimeError):
            self.call(self.a, "submit", answers=answers(), **key)
        with self.assertRaises(ValueError):
            self.call(self.manager, "reassign", inspector=self.one["id"], note="更换", **key)
        key = self.call(self.manager, "reassign", inspector=self.b["id"], note="更换", **key)
        with self.assertRaises(PermissionError):
            self.call(self.a, "detail", **key)
        self.assertEqual(self.list_for(self.a)["rows"], [])
        with self.assertRaises(PermissionError):
            self.call({**self.b, "auth_version": 0}, "accept", **key)
        self.con.execute("UPDATE users SET active=0 WHERE id=?", (self.b["id"],))
        with self.assertRaises(PermissionError):
            self.call(self.b, "accept", **key)
        with self.assertRaises(ValueError):
            self.plan(mode="special", inspectors=[self.b["id"]])

    def test_draft_resubmit_rectify_redo_and_verify(self):
        self.publish()
        row = self.list_for(self.a)["rows"][0]
        key = self.call(self.a, "accept", id=row["id"], revision=row["revision"])
        partial = {"indication": {"status": "pass"}}
        key = self.call(self.a, "draft", **key, answers=partial)
        with self.assertRaises(ValueError):
            self.call(self.a, "submit", **key, answers=partial)
        self.assertEqual(self.call(self.a, "detail", **key)["state"], "draft")
        key = self.call(self.a, "submit", **key, answers=answers(issue=True))
        self.assertEqual(self.list_for(self.one)["rows"], [])
        key = self.call(self.manager, "return", **key, note="请补充证据")
        self.assertEqual(self.call(self.a, "detail", **key)["feedback"], "请补充证据")
        key = self.call(self.a, "submit", **key, answers=answers(issue=True))
        key = self.call(self.manager, "rectify", **key, note="请说明改进措施", deadline="2027-01-05")
        self.assertEqual(self.list_for(self.two, "2027-01")["other"], [])
        self.assertEqual(self.list_for(self.one, "2027-01")["other"][0]["state"], "rectify")
        one = self.call(self.one, "detail", **key)
        self.assertEqual(one["request"], "请说明改进措施")
        self.assertFalse({"inspector", "worker", "result", "source", "basis"} & one.keys())
        reply = dict(cause="模拟原因", measures="已改进", proof="虚构复核记录")
        with self.assertRaises(PermissionError):
            self.call(self.two, "reply", **key, **reply)
        with self.assertRaises(PermissionError):
            self.call(self.one, "audit", **key)
        with self.assertRaises(ValueError):
            self.call(self.one, "reply", **key, cause="缺少措施")
        key = self.call(self.one, "reply", **key, **reply)
        key = self.call(self.manager, "redo", **key, note="请补充佐证")
        self.assertEqual(self.call(self.one, "detail", **key)["feedback"], "请补充佐证")
        key = self.call(self.one, "reply", **key, **{**reply, "proof": "复核记录修订版"})
        key = self.call(self.manager, "verify", **key, note="已完成改进")
        self.assertEqual(self.call(self.one, "detail", **key)["state"], "verified")
        self.assertFalse(self.list_for(self.manager, "2027-01")["other"])
        with self.assertRaises(RuntimeError):
            self.call(self.one, "reply", **key, **reply)
        audit = self.call(self.manager, "audit", **key)
        self.assertEqual([r["revision"] for r in audit], list(range(1, len(audit) + 1)))
        self.assertEqual([r["action"] for r in audit], [
            "publish", "accept", "draft", "submit", "return", "submit", "rectify",
            "reply", "redo", "reply", "verify"])
        proofs = [json.loads(json.loads(r[0])["response"])["proof"] for r in self.con.execute(
            "SELECT snapshot FROM history WHERE action='reply' ORDER BY revision")]
        self.assertEqual(proofs, [reply["proof"], "复核记录修订版"])

    def test_direct_review_and_snapshot_restart(self):
        self.publish(mode="direct", inspectors=[], kind="archive")
        row = self.list_for(self.manager)["rows"][0]
        self.assertEqual((row["state"], row["inspector"]), ("accepted", self.manager["id"]))
        self.assertEqual(self.list_for(self.a)["rows"], [])
        key = self.call(self.manager, "submit", id=row["id"], revision=row["revision"],
                        answers=answers("archive"))
        before = self.call(self.manager, "detail", **key)
        self.assertEqual(before["grade"], "甲")
        backup = self.path.with_name("point.sqlite3")
        restored = self.path.with_name("restored.sqlite3")
        db.snapshot(self.path, backup)
        with self.assertRaises(ValueError):
            db.snapshot(self.path, backup)
        self.call(self.manager, "review", **key, note="完成")
        db.snapshot(backup, restored)
        db.initialize(restored)
        with closing(db.connect(restored)) as conn:
            self.assertEqual(workflow.handle(conn, self.manager, "detail", key), before)
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertFalse(conn.execute("PRAGMA foreign_key_check").fetchall())
            self.assertEqual(len(workflow.handle(conn, self.manager, "audit", key)), 2)
        self.assertEqual(self.call(self.manager, "detail", **key)["state"], "closed")

    def test_concurrent_submission_only_advances_once(self):
        self.publish()
        case = self.list_for(self.a)["rows"][0]
        key = self.call(self.a, "accept", id=case["id"], revision=case["revision"])
        barrier = threading.Barrier(2)

        def submit(issue):
            with closing(db.connect(self.path)) as conn:
                barrier.wait(timeout=10)
                try:
                    workflow.handle(conn, self.a, "submit", dict(**key, answers=answers(issue=issue)))
                except RuntimeError as error:
                    self.assertIn("更新", str(error))
                    return None
                return issue

        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = [ok for ok in pool.map(submit, [True, False]) if ok is not None]
        self.assertEqual(len(winners), 1)
        row = self.call(self.a, "detail", **key)
        self.assertEqual(row["nIssues"], int(winners[0]))
        self.assertEqual(row["revision"], key["revision"] + 1)
        with self.assertRaises(RuntimeError):
            self.call(self.a, "submit", id=row["id"], revision=row["revision"], answers=answers())
        self.assertEqual(len(self.call(self.manager, "audit", **key)), 3)

    def test_failed_audit_rolls_back_entire_publication_and_case(self):
        body, _ = self.plan(rows=roster(3))
        self.con.execute("""CREATE TEMP TRIGGER synthetic_failure BEFORE INSERT ON history
            WHEN NEW.item = 2 OR NEW.action = 'submit'
            BEGIN SELECT RAISE(ABORT, 'synthetic'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "synthetic"):
            self.call(self.manager, "publish", **body)
        self.assertFalse(self.con.in_transaction)
        for table in ("cases", "tasks", "history"):
            self.assertEqual(self.con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
        self.publish()
        case = self.list_for(self.a)["rows"][0]
        key = self.call(self.a, "accept", id=case["id"], revision=case["revision"])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "synthetic"):
            self.call(self.a, "submit", **key, answers=answers())
        row = self.call(self.manager, "detail", **key)
        self.assertEqual((row["state"], row["revision"], row["result"]), ("accepted", 2, {}))
        self.assertEqual(len(self.call(self.manager, "audit", **key)), 2)
