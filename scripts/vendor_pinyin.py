"""Fetch the pinned offline pinyin asset; verify integrity, never execute npm scripts."""
import base64
import hashlib
import io
import json
from pathlib import Path
import tarfile
from urllib.request import urlopen

VERSION = '3.29.5'
URL = f'https://registry.npmjs.org/pinyin-pro/-/pinyin-pro-{VERSION}.tgz'
INTEGRITY = 'Fk5YoRmtdHqJWqAuzYVG/NzvzeCbaG+ZEwbY6Nbps3QAIrvQQEtcm49frcyCM8i2b5najnzPDtYqrHRYTTiuwQ=='
ROOT = Path(__file__).resolve().parents[1]

def main():
    with urlopen(URL, timeout=30) as response:
        raw = response.read()
    if base64.b64encode(hashlib.sha512(raw).digest()).decode() != INTEGRITY:
        raise ValueError('Pinned package integrity mismatch')
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as package:
        meta = json.load(package.extractfile('package/package.json'))
        if meta['version'] != VERSION or meta['license'] != 'MIT':
            raise ValueError('Unexpected version/license')
        for member, destination in [('package/dist/index.js','pinyin-pro.js'),('package/LICENSE','pinyin-pro.LICENSE.txt')]:
            content = package.extractfile(member).read()
            (ROOT/'medical_admin/static'/destination).write_bytes(content)
            print(f'{destination}: {len(content)} bytes, sha256 {hashlib.sha256(content).hexdigest()}')

if __name__ == '__main__':
    main()
