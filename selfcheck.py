"""配布exeの動作確認。実際の登録データには触れない。"""
import json
from pathlib import Path
import tempfile
import traceback

def run(report):
    try:
        from storage import save_encrypted, load_data
        from portable import export_portable, import_portable
        import tkinter as tk
        data = [{'name': '起動検証', 'sender': {'姓': '検証'}, 'patterns': []}]
        with tempfile.TemporaryDirectory() as folder:
            local = Path(folder) / 'local.enc'
            package = Path(folder) / 'transfer.iapack'
            save_encrypted(local, data)
            assert load_data(local) == data
            export_portable(package, data, 'build-check-password')
            assert import_portable(package, 'build-check-password') == data
            root = tk.Tk()
            root.withdraw()
            root.update()
            root.destroy()
        result = {'ok': True, 'checks': ['DPAPI', 'password export/import', 'Tkinter']}
    except Exception:
        result = {'ok': False, 'error': traceback.format_exc()}
    Path(report).write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
    return 0 if result['ok'] else 1
