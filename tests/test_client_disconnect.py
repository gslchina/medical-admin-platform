"""In-memory transport failures against a disposable Store."""
import io
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from medical_admin.db import Store
from medical_admin.server import Handler


class Output(io.BytesIO):
    def __init__(self, fail_at=None, error=None):
        super().__init__()
        self.writes = 0
        self.fail_at = fail_at
        self.error = error or BrokenPipeError()

    def write(self, data):
        self.writes += 1
        if self.writes == self.fail_at:
            raise self.error
        return super().write(data)


class ClientDisconnect(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = Store(self.root / 'synthetic.sqlite3')
        self.server = SimpleNamespace(server_port=11000, store=self.store, lock=threading.RLock(),
                                      auth=Mock(), token='synthetic', login_token='fixture',
                                      backups=self.root / 'backups')
        self.change = json.dumps({'changes': [{'entity': 'departments', 'effective': '2026-01-01',
                                 'data': {'name': '合成科室', 'category': '临床', 'status': '启用'}}]}).encode()

    def request(self, path='/api/health', body=None, *, output=None, extra=0, media='application/json'):
        method = 'GET' if body is None else 'POST'
        payload = body or b''
        headers = (f'{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:11000\r\n'
                   f'X-App-Token: synthetic\r\nContent-Type: {media}\r\n'
                   f'Content-Length: {len(payload)+extra}\r\n\r\n')
        handler = Handler.__new__(Handler)
        handler.server = self.server
        handler.client_address = ('127.0.0.1', 11001)
        handler.rfile = io.BytesIO(headers.encode('ascii') + payload)
        handler.wfile = output if output is not None else Output()
        handler.handle_one_request()
        return handler.wfile.getvalue()

    def snapshot(self):
        view = self.store.view('2026-01-01')
        return view['revision'], [d['name'] for d in view['data']['departments']]

    def test_header_write_disconnect(self):
        before = self.snapshot()
        writer = Output(1, ConnectionResetError())
        self.request(output=writer)
        self.assertEqual(writer.writes, 1)
        self.assertEqual(self.snapshot(), before)
        self.assertIn(b'200 OK', self.request())

    def test_body_write_after_commit(self):
        revision, _ = self.snapshot()
        writer = Output(2)
        self.request('/api/save', self.change, output=writer)
        self.assertEqual(writer.writes, 2)
        current, departments = self.snapshot()
        self.assertGreater(current, revision)
        self.assertEqual(departments, ['合成科室'])
        self.assertIn(b'200 OK', self.request())
        self.assertEqual(self.snapshot(), (current, departments))

    def test_premature_eof_before_commit(self):
        before = self.snapshot()
        self.assertEqual(self.request('/api/save', self.change, extra=2), b'')
        self.assertEqual(self.snapshot(), before)

    def test_login_and_early_response(self):
        for path, body, media in [('/auth/login', b'_token=wrong', 'application/x-www-form-urlencoded'),
                                  ('/missing', None, 'application/json')]:
            with self.subTest(path=path):
                writer = Output(1, ConnectionAbortedError())
                self.request(path, body, media=media, output=writer)
                self.assertEqual(writer.writes, 1)

    def test_incomplete_stream_restore(self):
        before = self.snapshot()
        self.assertEqual(self.request('/api/restore', b'synthetic', extra=2,
                                      media='application/octet-stream'), b'')
        self.assertEqual(list(self.root.glob('restore-*.sqlite3')), [])
        self.assertEqual(self.snapshot(), before)

    def test_disconnect_after_streaming_restore_cleans_up(self):
        backup = self.store.backup(self.root / 'source')
        before = self.snapshot()
        writer = Output(2, ConnectionResetError())
        self.request('/api/restore', backup.read_bytes(), media='application/octet-stream', output=writer)
        self.assertEqual(writer.writes, 2)
        self.assertNotEqual(self.server.token, 'synthetic')
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(list(self.root.glob('restore-*.sqlite3')), [])

    def test_interrupted_socket_read(self):
        before = self.snapshot()
        for code in (10053, 10054):
            with self.subTest(code=code):
                error = OSError('synthetic socket read')
                error.winerror = code
                reader = type('InterruptedBody', (io.BytesIO,), {'read': Mock(side_effect=error)})
                with patch.object(io, 'BytesIO', reader):
                    self.assertEqual(self.request('/api/save', self.change), b'')
                self.assertEqual(self.snapshot(), before)

    def test_storage_errors_are_reported(self):
        before = self.snapshot()
        with patch.object(self.store, 'apply', side_effect=PermissionError('synthetic storage')):
            self.assertIn(b'500 Internal Server Error', self.request('/api/save', self.change))
        self.assertEqual(self.snapshot(), before)
