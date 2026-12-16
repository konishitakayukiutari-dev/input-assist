# 第三者ソフトウェアの表示

InputAssistの自作コードにはMITライセンスが適用されます。次の第三者ソフトウェアをMITへ再ライセンスするものではありません。

| ソフトウェア | このプロジェクトでの使用 | ライセンス等 |
|---|---|---|
| Python / 標準ライブラリ | 実行環境 | PSF License等。`licenses/Python-LICENSE.txt` |
| Tcl/Tk | TkinterのGUI実行部分 | 同梱のTcl/Tkライセンス表示 |
| cryptography 51.0.1 | パスワード付き配布の暗号化 | Apache-2.0またはBSD-3-Clause。`licenses/cryptography/` |
| cffi 2.1.1 | cryptographyの依存ライブラリ | 同梱LICENSE参照。`licenses/cffi/` |
| PyInstaller 6.22.3 | exeのビルド | GPLとBootloader Exception、関連ファイルのApache-2.0等。`licenses/pyinstaller/` |

ライセンスの全文は各ファイルを参照してください。PyInstallerのBootloader Exceptionにより、生成アプリ自体のライセンスを選択できます。

この公開用フォルダーにはPython本体、依存ライブラリ本体、生成exeを収録していません。ライセンス表示は開発環境と既存配布物から収集した参考資料です。独自ビルドのバイナリを再配布する場合は、そのバイナリに実際に含まれる部品（OpenSSLなどの組み込み依存も含む）の著作権・ライセンス・NOTICEを確認して添付してください。

参照先：

- https://docs.python.org/3/license.html
- https://github.com/pyca/cryptography
- https://cffi.readthedocs.io/
- https://pyinstaller.org/en/stable/license.html
