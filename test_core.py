import tempfile
import unittest
from pathlib import Path
from core import clean_full, copy_values, parse_table, sheet_csv_url, import_rows, save_data

class CoreTests(unittest.TestCase):
    def test_address_candidates(self):
        from core import split_address, address_candidates
        address = '大阪府大阪市淀川区西中島3丁目18-9　サンプルビル9階'
        result = split_address(address)
        self.assertEqual(result, {'都道府県': '大阪府', '市区町村': '大阪市淀川区', '町域': '西中島', '番地': '3丁目18-9', '建物名': 'サンプルビル9階'})
        values = copy_values({'住所': address})
        self.assertEqual(values['住所'], address)
        self.assertEqual(values['番地'], '3丁目18-9')
        self.assertEqual(split_address('東京都新宿区西新宿２丁目８番１号')['番地'], '２丁目８番１号')
        self.assertEqual(split_address('北海道札幌市中央区北一条西2丁目1-1')['町域'], '北一条西')
        self.assertEqual(split_address('京都府京都市下京区烏丸通七条下る1-2 建物')['市区町村'], '京都市下京区')
        self.assertEqual(split_address('神奈川県足柄上郡開成町吉田島1-2')['市区町村'], '足柄上郡開成町')
        manual = {'住所': address, '番地': '手動修正'}
        self.assertEqual(address_candidates(manual), manual)
        self.assertEqual(split_address('番地のない住所')['町域'], '番地のない住所')

    def test_vertical_sender_sheet(self):
        text = '■ テスト送信者情報,\n,\n名前,田中　太郎\nフリガナ,タナカ　タロウ\nふりがな,たなか　たろう\n会社名,テスト会社\n電話番号,090-0000-0000\n郵便番号,001-0001\n住所,大阪府テスト住所\n,\n■ シートと件数,\nシート,対象件数\n大阪,1000\n※ 注記は取り込まない,\n'
        headers, rows = parse_table(text)
        items = import_rows(headers, rows, {h: i for i, h in enumerate(headers)})
        self.assertEqual(len(items), 1)
        sender = items[0]['sender']
        self.assertEqual(sender['名前'], '田中　太郎')
        self.assertEqual(sender['姓'], '田中')
        self.assertEqual(sender['名'], '太郎')
        self.assertEqual(sender['名ふりがな'], 'たろう')
        self.assertEqual(sender['郵便番号'], '001-0001')
        self.assertNotIn('シート', sender)

    def test_vertical_tsv_and_quotes(self):
        headers, rows = parse_table('送信者情報\n名前\t田中太郎\n件名\t案内\nフル\t"”本文\n次の行”"')
        items = import_rows(headers, rows, {h: i for i, h in enumerate(headers)})
        self.assertNotIn('姓', items[0]['sender'])
        self.assertEqual(items[0]['patterns'][0]['フル'], '本文\n次の行')

    def test_horizontal_preamble(self):
        headers, rows = parse_table('説明,\n名前,会社名\n田中太郎,テスト社')
        self.assertEqual(headers, ['名前', '会社名'])
        self.assertEqual(rows, [['田中太郎', 'テスト社']])

    def test_copy_variants(self):
        result = copy_values({'姓': '田中', '名': '太郎', '姓ふりがな': 'たなか', '名ふりがな': 'たろう', '電話番号': '090－1234-5678', '郵便番号': '001-0001', '都道府県': '大阪府', '市区町村': '大阪市', '町域': '北区', '番地': '1-2', '建物名': 'ビル3F'})
        self.assertEqual(result['名前'], '田中太郎')
        self.assertEqual(result['ふりがな'], 'たなかたろう')
        self.assertEqual(result['電話番号（ハイフンなし）'], '09012345678')
        self.assertEqual(result['郵便番号（ハイフンなし）'], '0010001')
        self.assertEqual(result['住所'], '大阪府大阪市北区1-2ビル3F')
        self.assertEqual(result['建物名'], 'ビル3F')

    def test_quotes(self):
        for value in ['“本文”', '”本文”', '"本文"']:
            self.assertEqual(clean_full(value), '本文')
        self.assertEqual(clean_full('本文の“引用”です'), '本文の“引用”です')

    def test_multiline_import(self):
        headers, rows = parse_table('テンプレート名,パターン名,フル,電話番号\n共通,大阪,"""本文\n続き""",090-0000-0000\n共通,京都,京都版,090-0000-0000')
        items = import_rows(headers, rows, {h: i for i, h in enumerate(headers)})
        self.assertEqual(len(items), 1)
        self.assertEqual(len(items[0]['patterns']), 2)
        self.assertEqual(items[0]['patterns'][0]['フル'], '本文\n続き')

    def test_conflicting_sender(self):
        with self.assertRaises(ValueError):
            import_rows([], [['同じ', '田中'], ['同じ', '佐藤']], {'テンプレート名': 0, '姓': 1})

    def test_sheet_url(self):
        self.assertEqual(sheet_csv_url('https://docs.google.com/spreadsheets/d/abc_123/edit#gid=42'), 'https://docs.google.com/spreadsheets/d/abc_123/export?format=csv&gid=42')
        with self.assertRaises(ValueError):
            sheet_csv_url('https://example.com/spreadsheets/d/a/edit')

    def test_save_unicode(self):
        from storage import load_data, is_encrypted
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'templates.json'
            save_data(path, [{'name': '京都'}])
            self.assertTrue(is_encrypted(path))
            self.assertNotIn('京都'.encode('utf-8'), path.read_bytes())
            self.assertEqual(load_data(path), [{'name': '京都'}])

    def test_legacy_storage_and_corruption(self):
        from storage import load_data, is_encrypted, MAGIC
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'templates.json'
            path.write_text('[{"name":"legacy"}]', encoding='utf-8')
            self.assertFalse(is_encrypted(path))
            original = load_data(path)
            save_data(path, original)
            self.assertEqual(load_data(path), original)
            path.write_bytes(MAGIC + b'broken')
            with self.assertRaises(OSError):
                load_data(path)

if __name__ == '__main__':
    unittest.main()
