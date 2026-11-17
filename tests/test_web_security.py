"""Web boundaries against temporary synthetic data only."""
import http.client
import socket
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from medical_admin.auth import COOKIE
from medical_admin.db import Store
from medical_admin.server import Server, download_disposition


class WebSecurity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name)/'synthetic.sqlite3')
        self.server = Server(('127.0.0.1', 0), self.store, csp_mode=getattr(self,'csp_mode','observe'))
        self.session = self.server.auth.setup('synthetic-security-password')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def stop(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()

    def request(self, path, method='GET', body=None, headers=None, authenticated=True):
        h = {'Cookie': COOKIE+'='+self.session} if authenticated else {}
        h.update(headers or {})
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=15)
        connection.request(method, path, body=body, headers=h)
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return result


    def test_headers_cover_normal_redirect_and_standard_errors(self):
        cases = [('/', 'GET', None, {}, 200), ('/style.css','GET',None,{},200),
            ('/api/bootstrap','GET',None,{},200), ('/not-found','GET',None,{},404),
            ('/','DELETE',None,{},501), ('/','HEAD',None,{},501),
            ('/auth/login','POST','_token=bad&password=wrong',
             {'Content-Type':'application/x-www-form-urlencoded'},303)]
        for path, method, body, extra, status in cases:
            with self.subTest(path=path, method=method):
                code, headers, _ = self.request(path,method,body,extra)
                self.assertEqual(code,status)
                self.assertEqual(headers['X-Content-Type-Options'],'nosniff')
                self.assertEqual(headers['Referrer-Policy'],'same-origin')
                self.assertIn("script-src 'self'",headers['Content-Security-Policy'])
                self.assertIn("object-src 'none'",headers['Content-Security-Policy-Report-Only'])
                self.assertEqual(headers['Cache-Control'],'no-store')

    def test_denied_headers_are_also_protected(self):
        for path, extra, auth, status in [('/api/bootstrap',{},False,401),
            ('/api/health',{'Host':'evil.example'},True,403),
            ('/api/health',{'Origin':'null'},True,403)]:
            code, headers, _ = self.request(path,headers=extra,authenticated=auth)
            self.assertEqual(code,status)
            self.assertEqual(headers['X-Content-Type-Options'],'nosniff')
            self.assertIn('Content-Security-Policy-Report-Only',headers)

    def test_early_parser_and_server_errors_have_headers(self):
        for request, status in [(b'GET / HTTP/2.0\r\n\r\n',505),
            (b'GET / extra HTTP/1.1\r\n\r\n',400),
            (b'GET /'+b'a'*66000+b' HTTP/1.1\r\n\r\n',414),
            (b'GET / HTTP/1.1\r\n'+b'X-Test: a\r\n'*101+b'\r\n',431)]:
            with self.subTest(status=status):
                with socket.create_connection(('127.0.0.1',self.server.server_port),timeout=10) as c:
                    c.sendall(request)
                    data=b''
                    while b'\r\n\r\n' not in data:
                        part=c.recv(8192)
                        if not part:break
                        data+=part
                self.assertIn((' '+str(status)+' ').encode('ascii'),data.split(b'\r\n',1)[0])
                self.assertIn(b'X-Content-Type-Options: nosniff',data)
                self.assertIn(b'Content-Security-Policy:',data)
        with patch.object(self.store,'view',side_effect=RuntimeError('synthetic failure')):
            code, headers, _ = self.request('/api/state')
        self.assertEqual(code,500)
        self.assertEqual(headers['X-Content-Type-Options'],'nosniff')


    def test_download_names_strip_paths_controls_and_preserve_unicode(self):
        from urllib.parse import unquote
        for name in ['../合成".txt', 'C:\\folder\\合成.txt', '\r\n\x00\x1f\x7f', '', '..']:
            value=download_disposition(name)
            self.assertTrue(value.startswith('attachment; filename="'))
            self.assertTrue(all(32<=ord(c)<127 for c in value))
            decoded=unquote(value.split("filename*=UTF-8''",1)[1])
            self.assertTrue(decoded)
            self.assertFalse(any(c in decoded for c in '/\\"\r\n\x00\x1f\x7f'))
        self.assertIn('%E5%90%88%E6%88%90.txt',download_disposition('合成.txt'))

    def test_duplicate_and_malformed_hosts_are_rejected(self):
        for hosts in [[],['localhost:0'],['evil.example'],
            [f'localhost:{self.server.server_port}',f'localhost:{self.server.server_port}'],
            [f'127.0.0.1:{self.server.server_port},evil.example']]:
            c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=10)
            c.putrequest('GET','/api/health',skip_host=True)
            for host in hosts:c.putheader('Host',host)
            c.endheaders();r=c.getresponse();r.read();c.close();self.assertEqual(r.status,403,hosts)


if __name__ == '__main__': unittest.main()
