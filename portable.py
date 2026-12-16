"""PCやWindowsアカウントに依存しないパスワード付き配布形式。"""
import json
import os
from pathlib import Path
from storage import atomic_write

MAGIC = b'INPUTASSIST-PORTABLE-v1\x00'
MAX_SIZE = 20_000_000

def _key(password, salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    if not password:
        raise ValueError('パスワードを入力してください。')
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode('utf-8'))

def export_portable(path, data, password):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if len(password) < 12:
        raise ValueError('配布用パスワードは12文字以上にしてください。')
    raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
    if len(raw) > MAX_SIZE - 200:
        raise ValueError('配布データが大きすぎます（上限20MB）。')
    salt, nonce = os.urandom(16), os.urandom(12)
    header = MAGIC + salt + nonce
    payload = header + AESGCM(_key(password, salt)).encrypt(nonce, raw, header)
    atomic_write(path, payload)

def import_portable(path, password):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag
    with Path(path).open('rb') as file:
        raw = file.read(MAX_SIZE + 1)
    if len(raw) > MAX_SIZE:
        raise ValueError('配布ファイルが大きすぎます。')
    offset = len(MAGIC)
    if not raw.startswith(MAGIC) or len(raw) < offset + 28 + 16:
        raise ValueError('対応する配布ファイルではないか、ファイルが破損しています。')
    salt, nonce = raw[offset:offset+16], raw[offset+16:offset+28]
    header = raw[:offset+28]
    try:
        plain = AESGCM(_key(password, salt)).decrypt(nonce, raw[len(header):], header)
    except InvalidTag:
        raise ValueError('パスワードが違うか、ファイルが破損・変更されています。') from None
    return json.loads(plain.decode('utf-8'))
