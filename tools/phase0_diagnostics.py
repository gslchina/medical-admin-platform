"""One diagnostic rerun; never feeds its result back into the primary gate."""
from contextlib import contextmanager, ExitStack
from datetime import datetime
import io
import json
import os
import subprocess
import time
import unittest
from unittest.mock import patch


def process_snapshot():
    if os.name != 'nt':
        return {'unavailable': 'Windows process counters unavailable on this platform'}
    command = "@(Get-Process chrome,node,python,pythonw -ErrorAction SilentlyContinue | Select-Object Id,ProcessName,CPU,WorkingSet64) | ConvertTo-Json -Compress"
    try:
        proc = subprocess.run(['powershell', '-NoProfile', '-Command', command],
            capture_output=True, encoding='utf-8', timeout=10)
        if proc.returncode:
            return {'unavailable': proc.stderr, 'exitCode': proc.returncode}
        rows = json.loads(proc.stdout or '[]')
        if isinstance(rows, dict): rows = [rows]
        return {'counts': {name: sum(r['ProcessName'] == name for r in rows)
            for name in ('chrome', 'node', 'python', 'pythonw')}, 'processes': rows,
            'units': 'CPU cumulative seconds; WorkingSet64 bytes; null means unreadable'}
    except Exception as exc:
        return {'unavailable': f'{type(exc).__name__}: {exc}'}


class Diagnostics:
    def __init__(self, registry):
        self.known = registry['knownFailures']
        self.records = []
        self.active = None
        self.steps = {}

    @contextmanager
    def timing(self):
        original = unittest.TestCase._callSetUp
        owner = self
        def setup(test):
            owner.active = test.id()
            owner.steps[owner.active] = []
            start = time.perf_counter()
            try: return original(test)
            finally:
                owner.steps[test.id()].append({'step': 'setUp total', 'seconds': time.perf_counter()-start})
                owner.active = None
        def wrap(original, label):
            def call(obj, *args, **kwargs):
                start = time.perf_counter()
                try: return original(obj, *args, **kwargs)
                finally:
                    if owner.active:
                        owner.steps[owner.active].append({'step': label, 'seconds': time.perf_counter()-start})
            return call
        from playwright.sync_api import Page, Locator
        with ExitStack() as stack:
            stack.enter_context(patch.object(unittest.TestCase, '_callSetUp', setup))
            for cls, method in ((Page,'goto'), (Page,'wait_for_selector'), (Locator,'fill'), (Locator,'click')):
                stack.enter_context(patch.object(cls, method, wrap(getattr(cls, method), method)))
            yield

    def capture(self, test, err, kind):
        if kind == 'failure' and test.id() in self.known: return
        import traceback
        self.records.append({'test': test.id(), 'kind': kind,
            'at': datetime.now().astimezone().isoformat(),
            'errorType': f'{err[0].__module__}.{err[0].__name__}',
            'traceback': ''.join(traceback.format_exception(*err)),
            'setUp': list(self.steps.get(test.id(), [])), 'processSnapshot': process_snapshot()})

    def finish(self, output, loader=None):
        loader = loader or unittest.defaultTestLoader.loadTestsFromName
        reruns = {}
        for record in self.records:
            if record['test'] in reruns:
                record['diagnosticRerun'] = reruns[record['test']]
                continue
            stream = io.StringIO()
            try:
                result = unittest.TextTestRunner(stream=stream, verbosity=2).run(loader(record['test']))
                passed = result.testsRun == 1 and result.wasSuccessful() and not result.skipped
            except Exception:
                import traceback
                stream.write(traceback.format_exc()); passed = False
            record['diagnosticRerun'] = {'passed': passed, 'log': stream.getvalue()}
            reruns[record['test']] = record['diagnosticRerun']
            print('诊断重跑：' + ('通过' if passed else '失败') + ' ' + record['test'] + '（不影响原闸门）', flush=True)
        output.mkdir(parents=True, exist_ok=True)
        (output/'FLAKES.json').write_text(json.dumps(self.records, ensure_ascii=False, indent=2), encoding='utf-8')
        parts = ['# 未登记失败诊断\n\n诊断重跑不计入通过数，不改变首次失败和退出码。\n']
        for r in self.records:
            parts.append(f"## {r['test']}\n\n时间：{r['at']}；类型：{r['errorType']}\n\n```text\n{r['traceback']}\n```\n\n"
                + '进程快照与 setUp 计时：\n\n```json\n' + json.dumps({k:r[k] for k in ('processSnapshot','setUp')},ensure_ascii=False,indent=2)
                + '\n```\n\n诊断重跑：' + ('通过' if r['diagnosticRerun']['passed'] else '失败')
                + '\n\n```text\n' + r['diagnosticRerun']['log'] + '\n```\n')
        if not self.records: parts.append('\n本次无未登记失败或错误，未执行诊断重跑。\n')
        (output/'FLAKES.md').write_text('\n'.join(parts), encoding='utf-8')
