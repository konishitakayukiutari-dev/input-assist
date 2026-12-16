import copy
import json
import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from core import FIELDS, BODY_FIELDS, IMPORT_FIELDS, clean_full, copy_values, parse_table, fetch_sheet, import_rows, save_data
from storage import load_data, is_encrypted
from portable import export_portable, import_portable
from core import ADDRESS_FIELDS, address_candidates, split_address

DATA_PATH = Path(os.environ.get('APPDATA', str(Path.home()))) / 'InputAssist' / 'templates.json'

class ScrollFrame(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        canvas = tk.Canvas(self, highlightthickness=0, background='#f3f5f9')
        bar = ttk.Scrollbar(self, orient='vertical', command=canvas.yview)
        self.body = ttk.Frame(canvas, padding=16)
        window = canvas.create_window((0, 0), window=self.body, anchor='nw')
        self.body.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(window, width=e.width))
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)
        def wheel(event):
            canvas.yview_scroll(-int(event.delta / 120), 'units')
        def install(widget):
            widget.bind('<MouseWheel>', wheel, add='+')
            for child in widget.winfo_children():
                install(child)
        self.install_wheel = lambda: install(self)

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('入力アシスト')
        self.geometry('1000x760')
        self.minsize(780, 540)
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('.', font=('Yu Gothic UI', 10))
        style.configure('TFrame', background='#f3f5f9')
        style.configure('TLabel', background='#f3f5f9')
        style.configure('TButton', padding=(12, 7))
        style.configure('Copy.TButton', padding=(8, 5))
        style.configure('Title.TLabel', font=('Yu Gothic UI', 20, 'bold'))
        self.data = []
        self.selected = None
        self.pattern_index = 0
        self.jobs = queue.Queue()
        self.status = tk.StringVar(value='テンプレートを作成するか、シートから取り込んでください。')
        try:
            if DATA_PATH.exists():
                self.data = self.validate(load_data(DATA_PATH))
                if not is_encrypted(DATA_PATH):
                    save_data(DATA_PATH, self.data)
        except Exception as exc:
            messagebox.showerror('保存データの読み込み', f'データを読み込めません。元ファイルは変更しません。\n{exc}')
            self.destroy()
            return
        top = ttk.Frame(self, padding=18)
        top.pack(fill='x')
        ttk.Label(top, text='入力アシスト', style='Title.TLabel').pack(side='left')
        self.pinned = tk.BooleanVar()
        ttk.Checkbutton(top, text='常に手前に表示', variable=self.pinned, command=lambda: self.attributes('-topmost', self.pinned.get())).pack(side='right')
        tools = ttk.Frame(self, padding=(18, 0, 18, 12))
        tools.pack(fill='x')
        for label, command in [('＋ 作成', lambda: self.editor()), ('編集', self.edit_current), ('複製', self.duplicate), ('削除', self.delete), ('シート取込', self.import_dialog), ('バックアップ', self.backup), ('復元', self.restore)]:
            ttk.Button(tools, text=label, command=command).pack(side='left', padx=(0, 5))
        selector = ttk.Frame(self, padding=(18, 0, 18, 12))
        sharing = ttk.Frame(self, padding=(18, 0, 18, 10))
        sharing.pack(fill='x')
        ttk.Label(sharing, text='別PCへ配布').pack(side='left', padx=(0, 10))
        ttk.Button(sharing, text='パスワード付き書き出し', command=self.export_shared).pack(side='left')
        ttk.Button(sharing, text='配布ファイル読み込み', command=self.import_shared).pack(side='left', padx=8)
        selector.pack(fill='x')
        ttk.Label(selector, text='使用テンプレート').pack(side='left')
        self.template_combo = ttk.Combobox(selector, state='readonly', width=40)
        self.template_combo.pack(side='left', padx=12)
        self.template_combo.bind('<<ComboboxSelected>>', self.select)
        self.content = ttk.Frame(self)
        self.content.pack(fill='both', expand=True)
        ttk.Label(self, textvariable=self.status, padding=12).pack(fill='x')
        self.refresh()
        self.after(150, self.poll)

    @staticmethod
    def validate(data):
        if not isinstance(data, list):
            raise ValueError('テンプレート一覧ではありません。')
        for item in data:
            if not isinstance(item, dict) or not isinstance(item.get('name'), str) or not isinstance(item.get('sender'), dict) or not isinstance(item.get('patterns'), list):
                raise ValueError('テンプレートの形式が正しくありません。')
            if not all(isinstance(k, str) and isinstance(v, str) for k, v in item['sender'].items()):
                raise ValueError('送信者情報の形式が正しくありません。')
            for p in item['patterns']:
                if not isinstance(p, dict) or not isinstance(p.get('name'), str) or not all(isinstance(v, str) for v in p.values()):
                    raise ValueError('パターンの形式が正しくありません。')
        return data

    def commit(self, data):
        try:
            save_data(DATA_PATH, data)
        except OSError as exc:
            messagebox.showerror('保存できません', str(exc), parent=self)
            return False
        self.data = data
        return True

    def refresh(self, index=None):
        self.template_combo['values'] = [x['name'] for x in self.data]
        if self.data:
            self.selected = min(index if index is not None else (self.selected or 0), len(self.data) - 1)
            self.template_combo.current(self.selected)
        else:
            self.selected = None
            self.template_combo.set('')
        self.render()

    def select(self, event=None):
        self.selected = self.template_combo.current()
        self.pattern_index = 0
        self.render()

    def copy_text(self, value, label):
        if not value:
            self.status.set(f'{label} は未登録です。')
            return
        self.clipboard_clear()
        self.clipboard_append(value)
        self.status.set(f'{label}をコピーしました。入力先で Ctrl＋V を押してください。')

    def render(self):
        for widget in self.content.winfo_children():
            widget.destroy()
        if self.selected is None:
            ttk.Label(self.content, text='「＋ 作成」から送信者情報と文章パターンを登録しましょう。', padding=30).pack()
            return
        item = self.data[self.selected]
        notebook = ttk.Notebook(self.content)
        notebook.pack(fill='both', expand=True, padx=18)
        sender = ScrollFrame(notebook)
        notebook.add(sender, text='送信者情報')
        values = copy_values(item['sender'])
        sender.body.columnconfigure(1, weight=1)
        name_groups = {
            '名前': ('姓', '名'),
            'フリガナ': ('姓フリガナ', '名フリガナ'),
            'ふりがな': ('姓ふりがな', '名ふりがな'),
        }
        split_fields = {field for pair in name_groups.values() for field in pair}
        split_fields.update(ADDRESS_FIELDS + ['都道府県〜町域', '電話番号（ハイフンなし）', '郵便番号（ハイフンなし）'])
        priority = ['名前', 'フリガナ', 'ふりがな', '会社名', 'フォーム用メールアドレス', '電話番号', '郵便番号', '住所']
        ordered = priority + [key for key in values if key not in priority]
        row = 0
        for key in ordered:
            value = values[key]
            if key in split_fields:
                continue
            ttk.Label(sender.body, text=key, width=18).grid(row=row, column=0, sticky='w', pady=5)
            ttk.Label(sender.body, text=value or '未登録', wraplength=600 if key == '住所' else 240).grid(row=row, column=1, columnspan=2 if key == '住所' else 1, sticky='w', padx=10)
            actions = ttk.Frame(sender.body)
            if key == '住所':
                row += 1
                actions.grid(row=row, column=0, columnspan=3, sticky='w', pady=(2, 8))
            else:
                actions.grid(row=row, column=2, sticky='w', pady=3)
            buttons = [('コピー', key)]
            if key in name_groups:
                family, given = name_groups[key]
                buttons = [('フルコピー', key), ('姓コピー', family), ('名コピー', given)]
            elif key in ['電話番号', '郵便番号']:
                buttons = [('フルコピー', key), ('ハイフンなし', key + '（ハイフンなし）')]
            elif key == '住所':
                buttons = [('フルコピー', '住所'), ('都道府県', '都道府県'), ('市区町村', '市区町村'), ('町域', '町域'), ('番地', '番地'), ('建物', '建物名'), ('県〜町域', '都道府県〜町域')]
            for title, field in buttons:
                copied = values[field]
                button = ttk.Button(actions, text=title, style='Copy.TButton',
                                    command=lambda v=copied, k=field: self.copy_text(v, k))
                button.pack(side='left', padx=(0, 4))
                if not copied:
                    button.configure(state='disabled')
            row += 1
        sender.install_wheel()
        body = ttk.Frame(notebook, padding=16)
        notebook.add(body, text='入力情報・文章パターン')
        if not item['patterns']:
            ttk.Label(body, text='編集画面で大阪・京都などのパターンを追加してください。').pack()
            return
        combo = ttk.Combobox(body, state='readonly', values=[p['name'] for p in item['patterns']])
        combo.pack(fill='x', pady=(0, 12))
        combo.current(min(self.pattern_index, len(item['patterns']) - 1))
        area = ttk.Frame(body)
        area.pack(fill='both', expand=True)
        def show(event=None):
            self.pattern_index = combo.current()
            for w in area.winfo_children():
                w.destroy()
            p = item['patterns'][self.pattern_index]
            for key in BODY_FIELDS:
                value = clean_full(p.get(key, '')) if key == 'フル' else p.get(key, '')
                line = ttk.Frame(area)
                line.pack(fill='x', pady=(6, 3))
                count = f'  {len(value)}文字'
                limit = 500 if key == '500文字' else 200 if key == '200文字' else None
                if limit and len(value) > limit:
                    count += '（上限超過）'
                ttk.Label(line, text=key + count).pack(side='left')
                ttk.Button(line, text='コピー', command=lambda v=value, k=key: self.copy_text(v, k)).pack(side='right')
                text = tk.Text(area, height=1 if key == '件名' else 5, wrap='word', font=('Yu Gothic UI', 10))
                text.insert('1.0', value)
                text.configure(state='disabled')
                text.pack(fill='both', expand=key != '件名')
        combo.bind('<<ComboboxSelected>>', show)
        show()

    def edit_current(self):
        if self.selected is not None:
            self.editor(self.selected)

    def duplicate(self):
        if self.selected is None:
            return
        item = copy.deepcopy(self.data[self.selected])
        item['name'] += '（コピー）'
        if self.commit(self.data + [item]):
            self.refresh(len(self.data) - 1)

    def delete(self):
        if self.selected is not None and messagebox.askyesno('削除', '選択中のテンプレートを削除しますか？'):
            data = copy.deepcopy(self.data)
            del data[self.selected]
            if self.commit(data):
                self.refresh()

    def editor(self, index=None):
        item = copy.deepcopy(self.data[index]) if index is not None else {'name': '', 'sender': {}, 'patterns': []}
        item['sender'] = address_candidates(item['sender'])
        win = tk.Toplevel(self)
        win.title('テンプレート作成・編集')
        win.geometry('800x740')
        win.transient(self)
        win.grab_set()
        heading = ttk.Frame(win, padding=12)
        heading.pack(fill='x')
        ttk.Label(heading, text='テンプレート名').pack(side='left')
        name = tk.StringVar(value=item['name'])
        ttk.Entry(heading, textvariable=name, width=45).pack(side='left', padx=12)
        book = ttk.Notebook(win)
        book.pack(fill='both', expand=True, padx=12)
        sf = ScrollFrame(book)
        book.add(sf, text='送信者情報')
        ttk.Label(sf.body, text='住所の分割は候補です。確認して必要なら手動修正してください。\n分割欄が空の既存住所は自動補完します。姓名は分割登録してください。', wraplength=650).grid(row=0, column=0, columnspan=2, sticky='w', pady=10)
        variables = {}
        keys = ['住所'] + ADDRESS_FIELDS + [k for k in FIELDS if k not in ADDRESS_FIELDS] + ['名前', 'フリガナ', 'ふりがな']
        for row, key in enumerate(keys, 1):
            label = key + ('（フル表記の上書き・任意）' if key in ['名前', 'フリガナ', 'ふりがな', '住所'] else '')
            ttk.Label(sf.body, text=label).grid(row=row, column=0, sticky='w', pady=5)
            var = tk.StringVar(value=item['sender'].get(key, ''))
            variables[key] = var
            ttk.Entry(sf.body, textvariable=var, width=45).grid(row=row, column=1, sticky='ew', padx=10, pady=5)
        def divide_address():
            full = variables['住所'].get().strip()
            if not full:
                messagebox.showinfo('住所', '先にフル住所を入力してください。', parent=win)
                return
            if any(variables[k].get() for k in ADDRESS_FIELDS) and not messagebox.askyesno('住所を再分割', '現在の分割欄を自動判定した候補で置き換えますか？', parent=win):
                return
            for field, value in split_address(full).items():
                variables[field].set(value)
        ttk.Button(sf.body, text='住所を自動分割', command=divide_address).grid(row=1, column=2, padx=5)
        sf.body.columnconfigure(1, weight=1)
        sf.install_wheel()
        patterns = ttk.Notebook(book)
        book.add(patterns, text='大阪・京都などの文章パターン')
        editors = []
        def add_pattern(p=None):
            p = p or {}
            pane = ScrollFrame(patterns)
            patterns.add(pane, text=p.get('name', '新規パターン'))
            pattern_name = tk.StringVar(value=p.get('name', ''))
            ttk.Label(pane.body, text='パターン名（例：大阪）').pack(anchor='w')
            ttk.Entry(pane.body, textvariable=pattern_name).pack(fill='x', pady=6)
            widgets = {}
            for key in BODY_FIELDS:
                ttk.Label(pane.body, text=key + ('（外側の引用符を除去）' if key == 'フル' else '')).pack(anchor='w', pady=(10, 3))
                text = tk.Text(pane.body, height=2 if key == '件名' else 7, wrap='word', font=('Yu Gothic UI', 10), undo=True)
                text.insert('1.0', p.get(key, ''))
                text.pack(fill='x')
                widgets[key] = text
            removed = tk.BooleanVar(value=False)
            ttk.Checkbutton(pane.body, text='このパターンを削除する', variable=removed).pack(anchor='w', pady=12)
            editors.append((pattern_name, widgets, removed))
            pane.install_wheel()
            patterns.select(pane)
        for p in item['patterns']:
            add_pattern(p)
        if not item['patterns']:
            add_pattern()
        footer = ttk.Frame(win, padding=12)
        footer.pack(fill='x')
        ttk.Button(footer, text='＋ 文章パターン', command=add_pattern).pack(side='left')
        def save():
            if not name.get().strip():
                messagebox.showerror('入力確認', 'テンプレート名を入力してください。', parent=win)
                return
            if any(i != index and x['name'] == name.get().strip() for i, x in enumerate(self.data)):
                messagebox.showerror('入力確認', '同じテンプレート名があります。別の名前にしてください。', parent=win)
                return
            new_patterns = []
            for pn, widgets, removed in editors:
                if removed.get():
                    continue
                p = {k: w.get('1.0', 'end-1c') for k, w in widgets.items()}
                if not pn.get().strip() and not any(p.values()):
                    continue
                if not pn.get().strip():
                    messagebox.showerror('入力確認', '文章のあるパターンには名前を付けてください。', parent=win)
                    return
                p['name'] = pn.get().strip()
                p['フル'] = clean_full(p['フル'])
                new_patterns.append(p)
            if len({p['name'] for p in new_patterns}) != len(new_patterns):
                messagebox.showerror('入力確認', 'パターン名が重複しています。', parent=win)
                return
            over = [p['name'] for p in new_patterns if len(p['500文字']) > 500 or len(p['200文字']) > 200]
            if over and not messagebox.askyesno('文字数確認', '文字数上限を超える文章があります。切り詰めず保存しますか？\n' + '、'.join(over), parent=win):
                return
            result = {'name': name.get().strip(), 'sender': {k: v.get().strip() for k, v in variables.items()}, 'patterns': new_patterns}
            data = copy.deepcopy(self.data)
            if index is None:
                data.append(result)
            else:
                data[index] = result
            if self.commit(data):
                win.destroy()
                self.refresh(index if index is not None else len(data) - 1)
                self.status.set('テンプレートを保存しました。')
        ttk.Button(footer, text='保存', command=save).pack(side='right')
        ttk.Button(footer, text='キャンセル', command=win.destroy).pack(side='right', padx=8)

    def export_shared(self):
        if not self.data:
            messagebox.showinfo('配布', '先にテンプレートを登録してください。', parent=self)
            return
        password = simpledialog.askstring('配布用パスワード', '全テンプレート・送信者情報・文章を含めて書き出します。\n12文字以上のパスワードを設定してください。\n受け取る人には別の手段で伝えてください。', show='*', parent=self)
        if password is None:
            return
        if len(password) < 12:
            messagebox.showerror('パスワード', '12文字以上にしてください。', parent=self)
            return
        confirm = simpledialog.askstring('パスワード確認', '同じパスワードをもう一度入力してください。', show='*', parent=self)
        if confirm is None:
            return
        if password != confirm:
            messagebox.showerror('パスワード', 'パスワードが一致しません。', parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension='.iapack', initialfile='入力アシスト_配布用.iapack', filetypes=[('パスワード付き配布ファイル', '*.iapack')])
        if not path:
            return
        try:
            export_portable(path, self.data, password)
            self.status.set(f'全{len(self.data)}件を暗号化して書き出しました。パスワードは保存していません。')
        except Exception as exc:
            messagebox.showerror('配布ファイルの保存エラー', str(exc), parent=self)

    def import_shared(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[('パスワード付き配布ファイル', '*.iapack')])
        if not path:
            return
        password = simpledialog.askstring('配布ファイルの読み込み', '配布元から受け取ったパスワードを入力してください。', show='*', parent=self)
        if password is None:
            return
        try:
            data = self.validate(import_portable(path, password))
            summary = '\n'.join(item['name'] for item in data[:10])
            if not messagebox.askyesno('置き換えの確認', f'{len(data)}件のテンプレートを読み込みます。\n{summary}\n\n現在の登録内容をすべて置き換えます。\n必要なら先にバックアップしてください。続けますか？', parent=self):
                return
            if self.commit(data):
                self.pattern_index = 0
                self.refresh(0)
                self.status.set('配布データを読み込み、このWindowsユーザー専用に暗号化して保存しました。')
        except Exception as exc:
            messagebox.showerror('配布ファイルの読み込みエラー', str(exc), parent=self)

    def backup(self):
        path = filedialog.asksaveasfilename(defaultextension='.iaenc', initialfile='入力アシスト_バックアップ.iaenc', filetypes=[('暗号化バックアップ', '*.iaenc')])
        if path:
            try:
                save_data(path, self.data)
                self.status.set('暗号化バックアップを保存しました。復元には同じWindowsユーザー環境が必要です。')
            except OSError as exc:
                messagebox.showerror('保存エラー', str(exc))

    def restore(self):
        path = filedialog.askopenfilename(filetypes=[('バックアップ', '*.iaenc *.json')])
        if not path:
            return
        try:
            data = self.validate(load_data(path))
            if messagebox.askyesno('復元', '現在のデータをバックアップの内容に置き換えますか？') and self.commit(data):
                self.refresh(0)
        except Exception as exc:
            messagebox.showerror('復元エラー', str(exc))

    def poll(self):
        try:
            callback = self.jobs.get_nowait()
            callback()
        except queue.Empty:
            pass
        self.after(150, self.poll)

    def import_dialog(self):
        win = tk.Toplevel(self)
        win.title('Googleスプレッドシートから取り込み')
        win.geometry('850x680')
        panel = ttk.Frame(win, padding=16)
        panel.pack(fill='both', expand=True)
        ttk.Label(panel, text='GoogleスプレッドシートのURL（表示中のタブのgidを使用）').pack(anchor='w')
        url = tk.StringVar()
        ttk.Entry(panel, textvariable=url).pack(fill='x', pady=8)
        ttk.Label(panel, text='ログインが必要なシートは、見出し行を含む範囲をコピーして下に貼り付けてください。\n既存データは変更せず、新しいテンプレートとして追加します。', wraplength=790).pack(anchor='w')
        text = tk.Text(panel, height=14, wrap='none', undo=True)
        text.pack(fill='both', expand=True, pady=12)
        status = tk.StringVar()
        ttk.Label(panel, textvariable=status).pack(anchor='w')
        buttons = ttk.Frame(panel)
        buttons.pack(fill='x', pady=10)
        def load_url():
            source = url.get().strip()
            status.set('取得中…')
            fetch_button.configure(state='disabled')
            def worker():
                try:
                    table = fetch_sheet(source)
                    def done(table=table):
                        if win.winfo_exists():
                            fetch_button.configure(state='normal')
                            status.set('取得しました。')
                            self.mapping_dialog(win, *table)
                    self.jobs.put(done)
                except Exception as exc:
                    error = str(exc)
                    def failed(error=error):
                        if win.winfo_exists():
                            fetch_button.configure(state='normal')
                            status.set('取得できません。表のコピー＆貼り付けも利用できます。')
                            messagebox.showerror('取得エラー', error, parent=win)
                    self.jobs.put(failed)
            threading.Thread(target=worker, daemon=True).start()
        def pasted():
            try:
                self.mapping_dialog(win, *parse_table(text.get('1.0', 'end-1c')))
            except Exception as exc:
                messagebox.showerror('取り込みエラー', str(exc), parent=win)
        def csv_file():
            path = filedialog.askopenfilename(parent=win, filetypes=[('CSV / TSV', '*.csv *.tsv')])
            if path:
                try:
                    raw = Path(path).read_bytes()
                    try:
                        value = raw.decode('utf-8-sig')
                    except UnicodeDecodeError:
                        value = raw.decode('cp932')
                    self.mapping_dialog(win, *parse_table(value))
                except Exception as exc:
                    messagebox.showerror('取り込みエラー', str(exc), parent=win)
        fetch_button = ttk.Button(buttons, text='URLから取得', command=load_url)
        fetch_button.pack(side='left')
        ttk.Button(buttons, text='貼り付けた表を読み込む', command=pasted).pack(side='left', padx=8)
        ttk.Button(buttons, text='CSVファイル', command=csv_file).pack(side='left')

    def mapping_dialog(self, parent, headers, rows):
        win = tk.Toplevel(parent)
        win.title('列の対応付け・プレビュー')
        win.geometry('850x730')
        ttk.Label(win, text=f'{len(rows)}件のデータを検出。縦型の項目・値の表は横型に変換済みです。\n同じテンプレート名の行は文章パターンとしてまとめます。姓名は明示的な空白区切りのみ分割します。', padding=14).pack(fill='x')
        sf = ScrollFrame(win)
        sf.pack(fill='both', expand=True)
        choices = ['取り込まない'] + [f'{i+1}: {h}' for i, h in enumerate(headers)]
        variables = {}
        aliases = {'弊社URL': ['弊社ＵＲＬ', 'URL'], 'フォーム用メールアドレス': ['メールアドレス'], '姓': ['苗字'], '名': ['下の名前']}
        for row, field in enumerate(IMPORT_FIELDS):
            ttk.Label(sf.body, text=field, width=24).grid(row=row, column=0, sticky='w', pady=4)
            combo = ttk.Combobox(sf.body, values=choices, state='readonly', width=32)
            combo.current(0)
            for i, header in enumerate(headers):
                if header.strip() in [field] + aliases.get(field, []):
                    combo.current(i + 1)
                    break
            combo.grid(row=row, column=1, padx=10, pady=4)
            sample = tk.StringVar()
            def preview(event=None, c=combo, s=sample):
                index = c.current() - 1
                s.set((rows[0][index] if index >= 0 and index < len(rows[0]) else '')[:60])
            combo.bind('<<ComboboxSelected>>', preview)
            preview()
            ttk.Label(sf.body, textvariable=sample, wraplength=280).grid(row=row, column=2, sticky='w')
            variables[field] = combo
        sf.install_wheel()
        def execute():
            mapping = {f: c.current() - 1 for f, c in variables.items() if c.current() > 0}
            if not mapping:
                messagebox.showerror('列の選択', '取り込む列を選んでください。', parent=win)
                return
            try:
                items = import_rows(headers, rows, mapping)
            except ValueError as exc:
                messagebox.showerror('取り込み内容の確認', str(exc), parent=win)
                return
            summary = '\n'.join(f'{x["name"]}：文章パターン {len(x["patterns"])}件' for x in items[:15])
            if not messagebox.askyesno('取り込みプレビュー', f'{len(items)}件のテンプレートを追加します。\n\n{summary}\n\n登録後に編集画面で姓名・住所の分割を確認してください。', parent=win):
                return
            names = {x['name'] for x in self.data}
            for item in items:
                base = item['name']
                n = 2
                while item['name'] in names:
                    item['name'] = f'{base} ({n})'
                    n += 1
                names.add(item['name'])
            if self.commit(self.data + items):
                win.destroy()
                parent.destroy()
                self.refresh(len(self.data) - len(items))
                self.status.set(f'{len(items)}件のテンプレートを取り込みました。')
        ttk.Button(win, text='内容を確認して取り込む', command=execute).pack(pady=12)

if __name__ == '__main__':
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == '--self-check':
        from selfcheck import run
        raise SystemExit(run(sys.argv[2]))
    App().mainloop()
