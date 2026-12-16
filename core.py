"""入力アシストのデータ処理。画面と独立して検証できる。"""
import csv
import io
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

FIELDS = ['姓', '名', '姓フリガナ', '名フリガナ', '姓ふりがな', '名ふりがな',
          '会社名', '会社名フリガナ', '会社名ふりがな', 'フォーム用メールアドレス',
          '電話番号', '郵便番号', '都道府県', '市区町村', '町域', '番地', '建物名',
          '部署名', '弊社URL', '企業人数', '役職名', '業種', '生年月日', '年齢', '性別']
BODY_FIELDS = ['件名', 'フル', '500文字', '200文字']
IMPORT_FIELDS = ['テンプレート名', 'パターン名', '名前', 'フリガナ', 'ふりがな', '住所'] + FIELDS + BODY_FIELDS

def normalize_label(value):
    value = re.sub(r'[\s　:：]+$', '', value.strip())
    return {'弊社ＵＲＬ': '弊社URL', 'メールアドレス': 'フォーム用メールアドレス',
            '氏名': '名前', '苗字': '姓', '本文': 'フル', '本文（フル）': 'フル'}.get(value, value)

def normalize_table(rows):
    rows = [r for r in rows if any(v.strip() for v in r)]
    # 横型の見出し行は縦型判定より優先する（例：名前,会社名）。
    for i, row in enumerate(rows):
        labels = [normalize_label(v) for v in row]
        if sum(v in IMPORT_FIELDS for v in labels) >= 2:
            return labels, rows[i + 1:]
    pairs = [(normalize_label(r[0]), r[1].strip()) for r in rows
             if len(r) >= 2 and normalize_label(r[0]) in IMPORT_FIELDS]
    if len({key for key, _ in pairs}) >= 2:
        values = {}
        for key, value in pairs:
            if key in values and values[key] != value:
                raise ValueError(f'「{key}」が複数あります。送信者情報または1パターンずつ取り込んでください。')
            values[key] = value
        if not values.get('テンプレート名'):
            title = next((r[0].strip().lstrip('■●◆ ').strip() for r in rows
                          if r[0].strip().startswith(('■', '●', '◆'))), '送信者情報')
            values['テンプレート名'] = title
        # 空白で明示的に区切られた姓名のみ分割。区切りなしは推測しない。
        for full, family, given in [('名前', '姓', '名'), ('フリガナ', '姓フリガナ', '名フリガナ'), ('ふりがな', '姓ふりがな', '名ふりがな')]:
            parts = values.get(full, '').split()
            if len(parts) == 2:
                values.setdefault(family, parts[0])
                values.setdefault(given, parts[1])
        return list(values), [list(values.values())]
    if len(rows) < 2:
        raise ValueError('見出し行と、1行以上のデータが必要です。')
    return rows[0], rows[1:]

def clean_full(value):
    value = value.strip()
    pairs = [('“', '”'), ('”', '”'), ('"', '"')]
    while len(value) >= 2 and any(value.startswith(a) and value.endswith(b) for a, b in pairs):
        value = value[1:-1].strip()
    return value

def no_hyphens(value):
    return re.sub(r'[-‐‑‒–—―−ー－\s]', '', value)

ADDRESS_FIELDS = ['都道府県', '市区町村', '町域', '番地', '建物名']

def split_address(address):
    """外部送信せず住所の分割候補を作る。原文は変更しない。"""
    result = dict.fromkeys(ADDRESS_FIELDS, '')
    rest = address.strip()
    prefecture = re.match(r'^(北海道|東京都|大阪府|京都府|.{2,3}?県)', rest)
    if prefecture:
        result['都道府県'] = prefecture[0]
        rest = rest[prefecture.end():].lstrip()
    municipality = re.match(r'^(?:.+?郡.+?[町村]|.+?市(?:[^0-9０-９\s]*?区)?|.+?区|.+?[町村])', rest)
    if not municipality:
        result['町域'] = rest
        return result
    result['市区町村'] = municipality[0]
    rest = rest[municipality.end():].lstrip()
    number = re.search(r'[0-9０-９]|[一二三四五六七八九十百]+(?:丁目|番地|番|号)', rest)
    if not number:
        result['町域'] = rest
        return result
    result['町域'] = rest[:number.start()].strip()
    rest = rest[number.start():]
    lot = re.match(r'(?:[0-9０-９一二三四五六七八九十百]+(?:丁目|番地|番|号|条|線|[-－−‐])?)+', rest)
    if lot:
        result['番地'] = lot[0]
        result['建物名'] = rest[lot.end():].strip()
    else:
        result['番地'] = rest
    return result

def address_candidates(sender):
    result = dict(sender)
    if sender.get('住所') and not any(sender.get(k) for k in ADDRESS_FIELDS):
        result.update(split_address(sender['住所']))
    return result

def copy_values(sender):
    sender = address_candidates(sender)
    result = {}
    for label, a, b in [('名前', '姓', '名'), ('フリガナ', '姓フリガナ', '名フリガナ'), ('ふりがな', '姓ふりがな', '名ふりがな')]:
        result[label] = sender.get(label) or sender.get(a, '') + sender.get(b, '')
        result[a] = sender.get(a, '')
        result[b] = sender.get(b, '')
    for key in FIELDS:
        if key not in result:
            result[key] = sender.get(key, '')
    for key in ['電話番号', '郵便番号']:
        result[key + '（ハイフンなし）'] = no_hyphens(sender.get(key, ''))
    result['住所'] = sender.get('住所') or ''.join(sender.get(k, '') for k in ['都道府県', '市区町村', '町域', '番地', '建物名'])
    result['都道府県〜町域'] = ''.join(sender.get(k, '') for k in ['都道府県', '市区町村', '町域'])
    return result

def parse_table(text):
    if not text.strip():
        raise ValueError('見出し行とデータを貼り付けてください。')
    delimiter = '\t' if '\t' in text else ','
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff')), delimiter=delimiter))
    if len(rows) < 2 or not rows[0]:
        raise ValueError('見出し行と、1行以上のデータが必要です。')
    headers, data = normalize_table(rows)
    if not data:
        raise ValueError('登録できるデータ行がありません。')
    return headers, data

def sheet_csv_url(url):
    parsed = urllib.parse.urlparse(url)
    match = re.fullmatch(r'/spreadsheets/d/([\w-]+)(?:/.*)?', parsed.path)
    if parsed.scheme != 'https' or parsed.hostname != 'docs.google.com' or not match:
        raise ValueError('https://docs.google.com/spreadsheets/d/… のURLを入力してください。')
    params = urllib.parse.parse_qs(parsed.query)
    fragment = urllib.parse.parse_qs(parsed.fragment)
    gid = fragment.get('gid', params.get('gid', ['0']))[0]
    if not gid.isdigit():
        raise ValueError('シートのgidが正しくありません。')
    return f'https://docs.google.com/spreadsheets/d/{match[1]}/export?format=csv&gid={gid}'

def fetch_sheet(url):
    request = urllib.request.Request(sheet_csv_url(url), headers={'User-Agent': 'InputAssist/1.0'})
    with urllib.request.urlopen(request, timeout=20) as response:
        data = response.read(5_000_001)
        if len(data) > 5_000_000:
            raise ValueError('シートが大きすぎます（上限5MB）。')
        text = data.decode('utf-8-sig')
        if 'text/html' in response.headers.get('Content-Type', '') or text.lstrip().lower().startswith('<!doctype html'):
            raise ValueError('このシートは直接取得できません。表をコピーして貼り付けてください。')
        return parse_table(text)

def import_rows(headers, rows, mapping):
    templates = {}
    for index, row in enumerate(rows, 1):
        values = {field: row[col].strip() if col < len(row) else '' for field, col in mapping.items()}
        name = values.get('テンプレート名') or f'取り込み {index}'
        item = templates.setdefault(name, {'name': name, 'sender': {}, 'patterns': []})
        for field in FIELDS + ['名前', 'フリガナ', 'ふりがな', '住所']:
            if values.get(field):
                old = item['sender'].get(field)
                if old and old != values[field]:
                    raise ValueError(f'{name} の {field} が行によって異なります。テンプレート名を分けてください。')
                item['sender'][field] = values[field]
        if any(values.get(f) for f in BODY_FIELDS):
            pattern = {f: values.get(f, '') for f in BODY_FIELDS}
            pattern['フル'] = clean_full(pattern['フル'])
            pattern['name'] = values.get('パターン名') or f'パターン {len(item["patterns"]) + 1}'
            item['patterns'].append(pattern)
    return list(templates.values())

def save_data(path, data):
    from storage import save_encrypted
    save_encrypted(path, data)
