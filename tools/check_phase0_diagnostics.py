"""Synthetic self-check; no business data, primary outcome never masked."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from phase0_diagnostics import Diagnostics
from run_phase0 import TrackingResult, classify


class FailsOnce(unittest.TestCase):
    calls = 0
    def test_probe(self):
        type(self).calls += 1
        self.assertGreater(type(self).calls, 1, 'synthetic unregistered failure')


def main():
    registry = {'knownFailures': {}, 'expectedFailures': {}}
    diagnostics = Diagnostics(registry)
    previous = TrackingResult.diagnostics
    try:
        TrackingResult.diagnostics = diagnostics
        FailsOnce.calls = 0
        with patch('phase0_diagnostics.process_snapshot', return_value={'counts': {'chrome': 2, 'node': 1, 'python': 1}}):
            result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=TrackingResult).run(
                unittest.defaultTestLoader.loadTestsFromTestCase(FailsOnce))
        primary = {'suite': {'executed': sorted(result.executed),
            'failures': [(t.id(), trace) for t, trace in result.failures]}}
        before, code = classify(primary, registry, False)
        with tempfile.TemporaryDirectory(prefix='phase0-diagnostic-selfcheck-') as folder:
            diagnostics.finish(Path(folder), loader=lambda _: unittest.defaultTestLoader.loadTestsFromTestCase(FailsOnce))
            records = json.loads((Path(folder)/'FLAKES.json').read_text(encoding='utf-8'))
            assert len(records) == 1 and records[0]['diagnosticRerun']['passed']
            assert records[0]['processSnapshot']['counts']['chrome'] == 2
            assert 'AssertionError' in records[0]['traceback']
            assert (Path(folder)/'FLAKES.md').exists()
        assert FailsOnce.calls == 2
        after, final_code = classify(primary, registry, False)
        assert before == after and code == final_code == 1
        print('SELF-CHECK: recorded=1 reruns=1 diagnosticPassed=1 primaryFailures=1 gateExitCode=1')
    finally:
        TrackingResult.diagnostics = previous


if __name__ == '__main__': main()
