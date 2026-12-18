"""Exercise the installed app with its own public data, outside the source tree."""
from contextlib import contextmanager
from email.parser import BytesParser
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

from PIL import Image
from pypdf import PdfReader


@contextmanager
def launch(executable):
    with tempfile.TemporaryDirectory() as tmp:
        ready = Path(tmp) / 'port'
        proc = subprocess.Popen([str(executable.resolve()), '--test-launch'], cwd=tmp)
        try:
            deadline = time.monotonic() + 60
            while not ready.exists() or not ready.stat().st_size:
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f'App startup failed: {proc.poll()}')
                time.sleep(0.1)
            port = int(ready.read_text(encoding='ascii'))
            yield port
        finally:
            (Path(tmp) / 'stop').touch()
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
        assert proc.returncode == 0
        with socket.socket() as sock:
            sock.settimeout(2)
            assert sock.connect_ex(('127.0.0.1', port)) != 0, 'Port still open'
        print('Clean shutdown, port released')


def verify(port):
    def request(path, body=None, headers=None):
        conn = HTTPConnection('127.0.0.1', port, timeout=60)
        try:
            conn.request('GET' if body is None else 'POST', path, body, headers or {})
            response = conn.getresponse()
            data = response.read()
            assert response.status == 200 and data, (path, response.status, data[:150])
            return data, response.getheader('Content-Type')
        finally:
            conn.close()

    def post(path, files, **options):
        meta = b'' if path == '/scan' else json.dumps(dict(options, files=[
            dict(name=name, size=len(data)) for name, data in files.items()])).encode()
        data, mime = request(path, meta + b''.join(files.values()), {
            'Origin': f'http://127.0.0.1:{port}', 'X-Local-Scan': '1', 'X-Meta-Length': str(len(meta))})
        parsed = BytesParser().parsebytes(f'Content-Type: {mime}\r\n\r\n'.encode() + data)
        parts = {part.get_param('name', header='Content-Disposition'): part.get_payload(decode=True)
                 for part in parsed.get_payload()}
        report = json.loads(parts.pop('report'))
        print(path, {k: len(v) for k, v in parts.items()}, flush=True)
        return report, parts

    for url in ('/', '/style.css', '/app.js', '/archive.js', '/tools.js', '/logo.svg',
                '/sample.json', '/sample.jpg', '/sample.pdf', '/import.svg'):
        request(url)
    cert = request('/certificate.jpg')[0]
    card = request('/card.jpg')[0]
    report, scan = post('/scan', {'证书.jpg': cert})
    assert report['orientation_method'] == 'pp_lcnet_doc_ori' and report['face_regions'] is not None
    assert report['checks']['rectified'] and report['checks']['long_edge_ge_2200']
    assert len(PdfReader(BytesIO(scan['pdf'])).pages) == 1
    _, compressed = post('/compress', {'样张.jpg': scan['jpg']}, limit=150)
    assert 0 < len(compressed['jpg']) <= 150000
    Image.open(BytesIO(compressed['jpg'])).verify()
    _, merged = post('/merge', {'正.jpg': card, '反.jpg': card}, scan=False)
    assert len(PdfReader(BytesIO(merged['pdf'])).pages) == 1
    originals = {'证书.jpg': compressed['jpg'], '拼版.pdf': merged['pdf']}
    _, archive = post('/pack', originals, name='样张')
    with ZipFile(BytesIO(archive['zip'])) as z:
        assert {name: z.read('样张/' + name) for name in originals} == originals
    report, extracted = post('/extract', {'样张.zip': archive['zip']})
    assert not report['warnings'] and len(extracted) == 3
    assert all(data in extracted.values() for data in originals.values())


if __name__ == '__main__':
    with launch(Path(sys.argv[1])) as port:
        verify(port)
