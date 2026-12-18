#!/usr/bin/env python3
"""PaperDock 本地工作台。请求之间不保存照片或结果，不提供目录浏览。"""
from __future__ import annotations

import argparse
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import signal
from zipfile import BadZipFile
import threading
import time

from PIL import Image

from .scanner.scan import pdf_bytes
from .images import compress, merge, scan_photo
from .documents import extract, pack, MAX_TOTAL, MAX_COUNT

ASSETS = Path(__file__).resolve().parent / 'web'
FILES = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/style.css': ('style.css', 'text/css'),
    '/tools.js': ('tools.js', 'text/javascript; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
    '/archive.js': ('archive.js', 'text/javascript; charset=utf-8'),
    '/logo.svg': ('logo.svg', 'image/svg+xml'),
    '/import.svg': ('import.svg', 'image/svg+xml'),
    '/certificate.jpg': ('certificate.jpg', 'image/jpeg'),
    '/card.jpg': ('card.jpg', 'image/jpeg'),
    '/sample.jpg': ('sample.jpg', 'image/jpeg'),
    '/sample.json': ('sample.json', 'application/json'),
}
MAX_BYTES = 50 * 1024 * 1024
MIME = {'jpg': 'image/jpeg', 'pdf': 'application/pdf', 'png': 'image/png', 'zip': 'application/zip'}


def process(action, content, meta_length, enhancement_level=2):
    if action == '/scan':
        return scan_photo(content, enhancement_level)
    # JSON header followed by raw file bytes. Names are labels, never local paths.
    if not 0 < meta_length <= min(len(content), 256 * 1024):
        raise ValueError('文件清单无效。')
    meta = json.loads(content[:meta_length])
    inputs = meta['files']
    if not 1 <= len(inputs) <= MAX_COUNT:
        raise ValueError('请选择 1 至 300 个文件。')
    offset = meta_length
    files = []
    for item in inputs:
        name, size = item['name'], item['size']
        if type(size) is not int or size <= 0 or not isinstance(name, str) or not name:
            raise ValueError('文件信息无效或文件为空。')
        if action in ('/compress', '/merge') and size > MAX_BYTES:
            raise ValueError('单张照片不能超过 50 MiB。')
        files.append((name, content[offset:offset+size]))
        offset += size
    if offset != len(content):
        raise ValueError('文件传输不完整。')
    if action == '/compress' and len(files) == 1:
        return compress(files[0][1], meta['limit'])
    if action == '/merge' and len(files) == 2:
        return merge(files[0][1], files[1][1], scan=meta['scan'],
                      enhancement_level=meta.get('enhancement_level', 2))
    if action == '/pack':
        return pack(files, meta['name'])
    if action == '/extract':
        return extract(files)
    raise ValueError('文件数量不匹配。')


def multipart(report, files):
    boundary = secrets.token_hex(24)
    chunks = []
    parts = {'report': json.dumps(report, ensure_ascii=False).encode(), **files}
    for key, content in parts.items():
        mime = 'application/json; charset=utf-8' if key == 'report' else MIME.get(key, 'application/octet-stream')
        filename = '' if key == 'report' else f'; filename="result.{key}"'
        header = (f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"{filename}\r\n'
                  f'Content-Type: {mime}\r\n\r\n')
        chunks.extend([header.encode(), content, b'\r\n'])
    chunks.append(f'--{boundary}--\r\n'.encode())
    return f'multipart/form-data; boundary={boundary}', chunks


class LocalServer(ThreadingHTTPServer):
    # 正常关闭时等待临时目录清理完成。
    daemon_threads = False

    def __init__(self, port):
        super().__init__(('127.0.0.1', port), Handler)
        self.host = f'127.0.0.1:{self.server_port}'
        self.origin = 'http://' + self.host
        self.gate = threading.Lock()
        self.last_seen = time.monotonic()


class Handler(BaseHTTPRequestHandler):
    timeout = 45

    def log_message(self, *args):
        pass  # 不记录请求及文件信息

    def respond(self, code, mime='text/plain; charset=utf-8', parts=()):
        if isinstance(parts, str):
            parts = [parts.encode()]
        if isinstance(parts, (bytes, bytearray)):
            parts = [parts]
        self.send_response(code)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(sum(len(part) for part in parts)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "img-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        for chunk in parts:
            self.wfile.write(chunk)

    def do_GET(self):
        if self.headers.get('Host') != self.server.host:
            return self.respond(403)
        name = self.path.split('?', 1)[0]
        if name == '/alive':
            self.server.last_seen = time.monotonic()
            return self.respond(204)
        if name == '/sample.pdf':
            jpg = (ASSETS / 'sample.jpg').read_bytes()
            with Image.open(io.BytesIO(jpg)) as image:
                return self.respond(200, 'application/pdf', pdf_bytes(jpg, *image.size, 'a4', False))
        if name not in FILES:
            return self.respond(404)
        filename, mime = FILES[name]
        self.server.last_seen = time.monotonic()
        self.respond(200, mime, (ASSETS / filename).read_bytes())

    def do_POST(self):
        if (self.headers.get('Host') != self.server.host
                or self.headers.get('Origin') != self.server.origin
                or self.headers.get('X-Local-Scan') != '1'):
            return self.respond(403)
        if self.path not in ('/scan', '/merge', '/compress', '/pack', '/extract'):
            return self.respond(404)
        try:
            size = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            size = 0
        if size <= 0 or 'Transfer-Encoding' in self.headers:
            return self.respond(400, parts='文件为空或传输不完整。')
        if size > (MAX_BYTES if self.path == '/scan' else MAX_TOTAL + 256*1024):
            return self.respond(413, parts='文件过大，请分批处理。')
        try:
            # 同一时间只处理一张，避免多标签页并行扫描多张高分辨率照片。
            with self.server.gate:
                self.server.last_seen = time.monotonic()
                content = self.rfile.read(size)
                if len(content) != size:
                    return self.respond(400, parts='图片传输不完整。')
                try:
                    enhancement_level = int(self.headers.get('X-Enhancement-Level', '2'))
                except ValueError:
                    raise ValueError('增强档位无效，请选择 0 到 4。')
                mime, chunks = multipart(*process(
                    self.path, content, int(self.headers.get('X-Meta-Length', '0')), enhancement_level
                ))
                self.server.last_seen = time.monotonic()
        except ValueError as exc:
            return self.respond(422, parts=str(exc))
        except (OSError, SyntaxError, Image.DecompressionBombError, BadZipFile, RuntimeError, KeyError, TypeError):
            return self.respond(422, parts='文件损坏、加密或格式不支持，请检查原件。')
        except Exception:
            return self.respond(500, parts='本机处理遇到问题，请重试或更换文件。')
        try:
            self.respond(200, mime, chunks)
        except (BrokenPipeError, ConnectionResetError):
            pass  # 扫描过程中关闭了页面


def main(argv=None):
    parser = argparse.ArgumentParser(description='PaperDock 本地工作台')
    parser.add_argument('--port', type=int, default=0, help='设为 0 自动分配可用端口')
    parser.add_argument('--idle-minutes', type=int, default=30, help='关闭所有页面后空闲退出，0 表示不自动退出')
    parser.add_argument('--open', action='store_true', help='打开系统默认浏览器')
    args = parser.parse_args(argv)
    with LocalServer(args.port) as server:
        print(server.origin + '/', flush=True)
        if args.open:
            import webbrowser
            webbrowser.open(server.origin + '/')
        # 应用退出时，停止接收新请求，等待正在运行的扫描清理临时照片。
        stopping = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: stopping.set())
        server.timeout = 1
        try:
            while not stopping.is_set() and (not args.idle_minutes or server.gate.locked() or
                   time.monotonic() - server.last_seen < args.idle_minutes * 60):
                server.handle_request()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
