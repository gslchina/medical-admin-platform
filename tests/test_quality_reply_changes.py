"""Only the changed field keys for this pending review may leave the server."""
import json
import unittest

import test_quality_cases as cases


class ReplyChanges(unittest.TestCase):
    base = cases.WorkbenchCases
    setUp, publish, call = base.setUp, base.publish, base.call
    submission, version, detail = base.submission, base.version, base.detail
    fields = dict(cause='合成原因', measures='合成措施', proof='索引甲')

    def start(self):
        key, = self.publish()
        self.call('submit_case', **self.submission([key]))
        self.call('rectify', **self.version(key), note='请核实', deadline='2026-12-30')
        return key

    def reply(self, key, **patch):
        self.call('reply', **self.version(key), **dict(self.fields, **patch))
        return self.detail(key)

    def redo(self, key):
        self.call('redo', **self.version(key), note='补充材料')

    def comparison(self, row, state, fields=()):
        self.assertEqual(row['state'], 'replied')
        self.assertEqual(row['replyComparison'], {'status': state, 'changed': list(fields)})
        self.assertTrue(all(set(h) == {'action', 'revision', 'at', 'note'} for h in row['history']))

    def test_compare_to_last_reply_only_then_require_manual_decision(self):
        key = self.start()
        self.assertNotIn('replyComparison', self.detail(key))
        first = self.reply(key)
        self.comparison(first, 'first')
        self.redo(key)
        self.assertNotIn('replyComparison', self.detail(key))
        second = self.reply(key, proof='索引乙')
        self.comparison(second, 'compared', ['proof'])
        self.assertEqual(second['feedback'], '补充材料')
        self.assertNotIn('索引甲', json.dumps(second, ensure_ascii=False))
        self.assertEqual(second, self.detail(key))
        self.redo(key)
        unchanged = self.reply(key, proof='索引乙')
        self.comparison(unchanged, 'compared')
        self.redo(key)
        third = self.reply(key, cause='新原因', measures='新措施', proof='索引乙')
        self.comparison(third, 'compared', ['cause', 'measures'])
        with self.assertRaises(cases.Conflict):
            self.call('verify', id=key, revision=second['revision'], note='旧版')
        self.assertEqual(self.detail(key), third)
        self.call('verify', **self.version(key), note='人工复核')
        final = self.detail(key)
        self.assertNotIn('replyComparison', final)
        self.assertEqual(final['state'], 'verified')

    def test_different_cases_at_identical_times_never_share_prior_evidence(self):
        one, two = self.start(), self.start()
        self.reply(one)
        self.reply(two, cause='另一条原因', proof='另一条索引')
        self.redo(two)
        self.redo(one)
        a = self.reply(one, proof='索引丙')
        b = self.reply(two, cause='另一条原因', proof='另一条索引')
        self.comparison(a, 'compared', ['proof'])
        self.comparison(b, 'compared')
        self.assertNotIn('另一条', json.dumps(a, ensure_ascii=False))

    def test_incomplete_or_wrong_history_is_never_reported_as_unchanged(self):
        for fault in ('malformed', 'invalid_field', 'other_item', 'stale', 'wrong_opinion', 'missing'):
            with self.subTest(fault=fault):
                key = self.start()
                old = self.reply(key)
                self.redo(key)
                now = self.reply(key)
                source = now if fault == 'stale' else old
                revision = source['revision']
                if fault == 'missing':
                    # Inject a missing step into the in-memory query result using a temporary view.
                    with self.con:
                        self.con.execute('CREATE TEMP VIEW quality_history AS SELECT * FROM main.quality_history '
                                         f'WHERE item!={key} OR revision!={revision}')
                else:
                    raw = self.con.execute('SELECT snapshot FROM quality_history WHERE item=? AND revision=?',
                                           (key, revision)).fetchone()[0]
                    obj = json.loads(raw)
                    if fault == 'other_item':
                        obj['id'] = key + 1
                    if fault == 'invalid_field':
                        obj['response'] = json.dumps(dict(self.fields, proof=None))
                    if fault == 'stale':
                        obj['response'] = json.dumps(dict(self.fields, proof='旧版结果'))
                    if fault == 'wrong_opinion':
                        with self.con:
                            self.con.execute("UPDATE quality_history SET note='错误意见' WHERE item=? AND action='redo'",
                                             (key,))
                    with self.con:
                        self.con.execute('UPDATE quality_history SET snapshot=? WHERE item=? AND revision=?',
                                         ('{' if fault == 'malformed' else json.dumps(obj), key, revision))
                self.comparison(self.detail(key), 'unavailable')
