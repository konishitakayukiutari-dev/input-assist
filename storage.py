"""Windows DPAPIによる現在のユーザー専用の暗号化保存。"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import tempfile

MAGIC = b'INPUTASSIST-DPAPI-v1\x00'

class Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]

def _crypt(data, decrypt=False):
    if os.name != 'nt':
        raise OSError('暗号化保存はWindows専用です。')
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    # CRYPTPROTECT_UI_FORBIDDEN。マシン共有フラグは指定しない。
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise OSError('暗号化／復号に失敗しました。同じWindowsユーザーで開いてください。', ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))

def load_data(path):
    raw = Path(path).read_bytes()
    if raw.startswith(MAGIC):
        raw = _crypt(raw[len(MAGIC):], decrypt=True)
    return json.loads(raw.decode('utf-8-sig'))

def is_encrypted(path):
    with Path(path).open('rb') as file:
        return file.read(len(MAGIC)) == MAGIC

def save_encrypted(path, data):
    payload = MAGIC + _crypt(json.dumps(data, ensure_ascii=False).encode('utf-8'))
    atomic_write(path, payload)

def atomic_write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + '.', suffix='.tmp', delete=False) as file:
            temporary = Path(file.name)
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
