"""Web boundaries against temporary synthetic data only."""
import http.client
import socket
import struct
import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from medical_admin.auth import COOKIE
from medical_admin.db import Store
from medical_admin.db import ValidationError
from medical_admin.office import Office
from medical_admin.server import Server, download_disposition, TARGET_CSP


def minimal_pdf(prefix=b''):
    stream=b'BT /F1 20 Tf 72 720 Td (PHASE1A PDF PREVIEW) Tj ET'
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        b'<< /Length '+str(len(stream)).encode('ascii')+b' >>\nstream\n'+stream+b'\nendstream']
    data=prefix+b'%PDF-1.4\n';offsets=[]
    for i,obj in enumerate(objects,1):
        offsets.append(len(data));data+=str(i).encode('ascii')+b' 0 obj\n'+obj+b'\nendobj\n'
    xref=len(data);data+=b'xref\n0 6\n0000000000 65535 f \n'
    data+=b''.join(f'{o:010d} 00000 n \n'.encode('ascii') for o in offsets)
    return data+b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+str(xref).encode('ascii')+b'\n%%EOF\n'


def minimal_jpeg():
    # Baseline grayscale 1x1, one zero DC coefficient and EOB (gray 128).
    def segment(marker,data):return b'\xff'+bytes([marker])+struct.pack('>H',len(data)+2)+data
    quant=segment(0xdb,b'\x00'+b'\x01'*64)
    frame=segment(0xc0,bytes.fromhex('080001000101011100'))
    counts=b'\x01'+b'\x00'*15
    huffman=segment(0xc4,b'\x00'+counts+b'\x00'+b'\x10'+counts+b'\x00')
    scan=segment(0xda,bytes.fromhex('010100003f00'))
    return b'\xff\xd8'+quant+frame+huffman+scan+b'\x3f\xff\xd9'


def minimal_webp():
    # One 1x1 VP8 keyframe, wrapped in the standard RIFF/WEBP chunk layout.
    frame=bytes.fromhex('3001009d012a010001000ec0fe25a400037000000000')
    chunk=b'VP8 '+struct.pack('<I',len(frame))+frame
    return b'RIFF'+struct.pack('<I',len(chunk)+4)+b'WEBP'+chunk


def bypass_samples():
    return {'p-script':b'<p><script>alert(1)</script>',
        'title-script':b'<title>x</title><script>alert(1)</script>',
        'comment-svg':b'<!--comment--><svg/>','mixed-case':b'<ScRiPt>x</ScRiPt>',
        'utf8-bom':b'\xef\xbb\xbf  <svg/>',
        'utf16le-bom':b'\xff\xfe'+'<svg/>'.encode('utf-16-le'),
        'utf16be-bom':b'\xfe\xff'+'<svg/>'.encode('utf-16-be'),
        'nul-spaced':b'<\x00s\x00c\x00r\x00i\x00p\x00t\x00>',
        'xml-svg':b'<?xml version="1.0"?><svg/>','html':b'<html>',
        'body-onload':b'<body onload="alert(1)">','iframe':b'<iframe src=x>'}


def format_samples():
    doc=io.BytesIO()
    with zipfile.ZipFile(doc,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>synthetic</w:t></w:r></w:p></w:body></w:document>')
    from openpyxl import Workbook
    wb=Workbook();wb.active['A1']='synthetic';sheet=io.BytesIO();wb.save(sheet);wb.close()
    empty=io.BytesIO()
    with zipfile.ZipFile(empty,'w'):pass
    ole=bytes.fromhex('d0cf11e0a1b11ae1')+b'\x00'*504
    return {'sample.docx':doc.getvalue(),'sample.xlsx':sheet.getvalue(),
        'sample.doc':ole,'sample.xls':ole,'sample.ppt':ole,'empty.zip':empty.getvalue(),
        'sample.7z':b"7z\xbc\xaf\x27\x1c"+b'\x00'*26,'sample.rar':b'Rar!\x1a\x07\x00'+b'\x00'*8,
        'gbk.txt':'合成材料'.encode('gbk'),'gbk.csv':'科室,数量\r\n合成,1'.encode('gbk'),
        'pixel.jpg':minimal_jpeg(),'pixel.webp':minimal_webp(),
        'valid.pdf':minimal_pdf(),'prefixed.pdf':minimal_pdf(b' \r\n'),
        'pixel.png':base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII='),
        'pixel.gif':base64.b64decode('R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==')}


class WebSecurity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name)/'synthetic.sqlite3')
        self.server = Server(('127.0.0.1', 0), self.store)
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

    def new_item(self):
        self.office=Office(self.store)
        self.item=self.office.change({'action':'save','revision':self.office.read()['revision'],
            'item':{'kind':'tasks','title':'合成附件安全测试','date':'2026-11-17','status':'待处理','priority':'中'}})['items'][0]

    def upload(self,name,content):
        result=self.office.change({'action':'upload','revision':self.office.read()['revision'],
            'id':self.item['id'],'name':name,'file':base64.b64encode(content).decode('ascii')})
        return next(f for f in result['files'] if f['name']==name)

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
                self.assertEqual(headers['Content-Security-Policy'],TARGET_CSP)
                self.assertNotIn('Content-Security-Policy-Report-Only',headers)
                self.assertEqual(headers['Cache-Control'],'no-store')

    def test_denied_headers_are_also_protected(self):
        for path, extra, auth, status in [('/api/bootstrap',{},False,401),
            ('/api/health',{'Host':'evil.example'},True,403),
            ('/api/health',{'Origin':'null'},True,403)]:
            code, headers, _ = self.request(path,headers=extra,authenticated=auth)
            self.assertEqual(code,status)
            self.assertEqual(headers['X-Content-Type-Options'],'nosniff')
            self.assertNotIn('Content-Security-Policy-Report-Only',headers)
            self.assertIn("object-src 'none'",headers['Content-Security-Policy'])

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

    def test_upload_format_matrix_and_byte_preservation(self):
        self.new_item()
        evidence=[]
        for name,content in format_samples().items():
            with self.subTest(format=name):
                f=self.upload(name,content)
                code,headers,download=self.request('/api/office/file?id='+f['id'])
                self.assertEqual(code,200);self.assertEqual(download,content)
                self.assertEqual(f['sha256'],hashlib.sha256(content).hexdigest())
                code,headers,preview=self.request('/api/office/file?id='+f['id']+'&view=1')
                self.assertEqual(preview,content)
                if name.startswith('gbk') or name.endswith(('.docx','.xlsx','.doc','.xls','.ppt','.zip','.7z','.rar')):
                    self.assertIn('attachment;',headers['Content-Disposition'])
                else:self.assertNotIn('Content-Disposition',headers)
                evidence.append(dict(sample=name,bytes=len(content),sha256=f['sha256'],upload=True,download=True,bytesPreserved=True,viewDisposition=headers.get('Content-Disposition','inline')))
        proof=Path(__file__).resolve().parents[1]/'tools/.cache/phase0/attachment-matrix.json'
        proof.parent.mkdir(parents=True,exist_ok=True)
        proof.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')

    def test_active_content_and_wrong_preview_signatures_are_rejected(self):
        self.new_item()
        active=[b'<svg></svg>',b'\xef\xbb\xbf \r\n<?xml version="1.0"?><!--x--><SvG/>',
            b' <!--lead--> <!DOCTYPE HTML><html></html>',b'<SCRIPT>alert(1)</SCRIPT>',
            '<!--x--><svg/>'.encode('utf-16')]
        for ext in ['.txt','.csv','.pdf','.png','.doc','.docx','.zip','.7z','.rar']:
            for body in active:
                with self.subTest(ext=ext,body=body[:25]):
                    with self.assertRaises(ValidationError):self.upload('active'+ext,body)
        for name,body in [('bad.png',b'not png'),('bad.jpg',b'not jpeg'),('bad.webp',b'not webp'),
            ('bad.gif',b'not gif'),('bad.pdf',b'X'*1024+minimal_pdf())]:
            with self.assertRaises(ValidationError):self.upload(name,body)
        self.assertEqual(self.office.read()['files'],[])

    def test_bypass_family_table(self):
        self.new_item();evidence=[]
        for family,body in bypass_samples().items():
            for ext in ['.png','.txt','.csv','.doc','.docx','.zip','.pdf']:
                with self.subTest(family=family,extension=ext):
                    try:f=self.upload('bypass'+ext,body)
                    except ValidationError:result='rejected'
                    else:
                        code,headers,data=self.request('/api/office/file?id='+f['id']+'&view=1')
                        self.assertEqual(code,200);self.assertEqual(data,body)
                        self.assertTrue(headers['Content-Disposition'].startswith('attachment;'))
                        result='download-only'
                    evidence.append(dict(family=family,extension=ext,result=result))
        proof=Path(__file__).resolve().parents[1]/'tools/.cache/phase0/bypass-matrix.json'
        proof.parent.mkdir(parents=True,exist_ok=True)
        proof.write_text(json.dumps(evidence,indent=2),encoding='utf-8')

    def test_plain_text_false_positives_and_filename_controls(self):
        self.new_item()
        for name,body,inline in [('draft.txt','<草稿>普通文本'.encode('utf-8'),True),
            ('middle.txt',b'ordinary text <ScRiPt>alert(1)',False),
            ('gbk.csv','科室,数量'.encode('gbk'),False),('quoted".txt',b'plain text',True)]:
            f=self.upload(name,body)
            code,headers,data=self.request('/api/office/file?id='+f['id']+'&view=1')
            self.assertEqual(code,200);self.assertEqual(data,body)
            self.assertEqual('Content-Disposition' not in headers,inline)
        for char in '/\\'+''.join(chr(i) for i in [*range(32),127]):
            with self.subTest(character=ord(char)):
                with self.assertRaises(ValidationError):self.upload('bad'+char+'.pdf',minimal_pdf())
        with self.assertRaises(ValidationError):self.upload('prefix.pdf',minimal_pdf(b'<p>'))

    def test_legacy_invalid_names_with_valid_pdf_restore_as_download(self):
        self.new_item();original=minimal_pdf();files=[]
        for index,name in enumerate(['../legacy.pdf','legacy\x01.pdf','legacy\x7f.pdf']):
            f=self.upload('seed'+str(index)+'.pdf',original)
            with self.store.connect() as c:c.execute('UPDATE office_files SET name=? WHERE id=?',(name,f['id']))
            files.append((f,name))
        backup=self.store.backup(Path(self.temp.name)/'synthetic-backups').read_bytes()
        payload=json.dumps({'file':base64.b64encode(backup).decode('ascii')}).encode('utf-8')
        code,_,_=self.request('/api/restore','POST',payload,{'Content-Type':'application/json','X-App-Token':self.server.token})
        self.assertEqual(code,200)
        for f,name in files:
            with self.subTest(name=name):
                with self.store.connect() as c:self.assertEqual(c.execute('SELECT name FROM office_files WHERE id=?',(f['id'],)).fetchone()[0],name)
                for suffix in ['', '&view=1']:
                    code,headers,body=self.request('/api/office/file?id='+f['id']+suffix)
                    self.assertEqual(code,200);self.assertEqual(body,original)
                    self.assertEqual(hashlib.sha256(body).hexdigest(),f['sha256'])
                    self.assertEqual(headers['Content-Type'],'application/octet-stream')
                    self.assertTrue(headers['Content-Disposition'].startswith('attachment;'))

    def test_restore_legacy_unsafe_attachment_without_altering_bytes(self):
        self.new_item();original=b'\xef\xbb\xbf <!--old--><svg onload="alert(1)"></svg>'
        f=self.upload('legacy.txt',b'previously accepted')
        legacy_name='../legacy"\r\n.svg';digest=hashlib.sha256(original).hexdigest()
        with self.store.connect() as c:
            c.execute('UPDATE office_files SET content=?,size=?,sha256=?,name=?,mime=? WHERE id=?',
                (original,len(original),digest,legacy_name,'image/svg+xml',f['id']))
        backup=self.store.backup(Path(self.temp.name)/'synthetic-backups').read_bytes()
        payload=json.dumps({'file':base64.b64encode(backup).decode('ascii')}).encode('utf-8')
        code,_,_=self.request('/api/restore','POST',payload,{'Content-Type':'application/json','X-App-Token':self.server.token})
        self.assertEqual(code,200)
        with self.store.connect() as c:
            row=c.execute('SELECT name,content,sha256 FROM office_files WHERE id=?',(f['id'],)).fetchone()
        self.assertEqual(tuple(row),(legacy_name,original,digest))
        for view in ['', '&view=1']:
            code,headers,body=self.request('/api/office/file?id='+f['id']+view)
            self.assertEqual(code,200);self.assertEqual(body,original)
            self.assertEqual(hashlib.sha256(body).hexdigest(),digest)
            self.assertEqual(headers['Content-Type'],'application/octet-stream')
            disposition=headers['Content-Disposition'];self.assertTrue(disposition.startswith('attachment;'))
            self.assertIn("filename*=UTF-8''",disposition)
            self.assertNotIn('\r',disposition);self.assertNotIn('\n',disposition);self.assertNotIn('../',disposition)

        proof=Path(__file__).resolve().parents[1]/'tools/.cache/phase0/legacy-restore.json'
        proof.parent.mkdir(parents=True,exist_ok=True)
        proof.write_text(json.dumps(dict(restored=True,bytesPreserved=True,sha256=digest,contentType=headers['Content-Type'],disposition=disposition),ensure_ascii=False,indent=2),encoding='utf-8')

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
