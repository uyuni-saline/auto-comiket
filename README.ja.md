# Auto Comiket

[中文](README.md) · [導入と移行](references/运行与迁移.md) · [X の確認手順](references/X品书巡查.md) · [Melonbooks](references/Melonbooks巡查.md)

Comike_Info の CSV と手元のカタログから、オフラインで使える会場マップを作成します。X のお品書きと Melonbooks の商品画像を整理し、目的の日のお品書きがまだ見つからないサークルを一覧で確認できます。Python のコマンドラインツールまたは Codex Skill として利用できます。

対象は **C109（2026 年 12 月 29～31 日）** です。他の開催回では日程、データベースの構成、商品判定ルールなどの調整が必要です。画面と詳細な手順は中国語です。

## オフラインで試す

Python 3.12 と Node.js 24 を用意し、リポジトリのルートまたは ZIP を展開した `auto-comiket` ディレクトリで実行します。Python の仮想環境を推奨します。

```sh
python -m pip install -r requirements.txt
python -B -X utf8 scripts/selftest.py
python -B -X utf8 scripts/comiket.py --root ../comiket-demo examples
python -B -X utf8 scripts/comiket.py --root ../comiket-demo check
```

テストには合成画像と模擬データを使います。サンプルは架空の CSV 2 版とブックマークファイル 1 つです。最新の CSV とブックマークからリンクがそれぞれ 2 件検出されます。カタログ DB は同梱していません。サンプルの番号でオンライン検索を行わないでください。

Codex Skill として使う場合は、`~/.codex/skills/auto-comiket/SKILL.md` の位置にファイルが来るように配置してください。

## 自分のデータを使う

ツールの外に作業ディレクトリ（例 `../comiket-work`）を作り、必要な入力を置きます。CSV とブックマークはファイル名の日付が最新のものを使います。

| 入力 | 用途 |
| --- | --- |
| `Comike_Info_YYYY-MM-DD_HH-MM-SS.csv` | スペース、色、サークル詳細 URL、作家、メモ、各種リンク |
| `bookmarks_YYYY_MM_DD.html` | Netscape 形式の Melonbooks サークルブックマーク |
| `webcatalog109.db` | 照合、マップ、X の確認、進捗表示に使う読み取り専用のカタログ |
| `webcatalog109Image1.db` | サークルカットと会場図。マップ作成時は必須 |

```sh
python -B -X utf8 scripts/comiket.py --root ../comiket-work check
python -B -X utf8 scripts/comiket.py --root ../comiket-work audit
python -B -X utf8 scripts/comiket.py --root ../comiket-work map
python -B -X utf8 scripts/comiket.py --root ../comiket-work prepare
```

- `audit` は CSV の各項目とカタログを照合します。`map` は日付やホール、色、作家名で絞り込める HTML を作成します。
- `prepare` はローカルで確認リストと別日同名の警告を作成します。ログインした環境で元投稿と画像の日付を確認し、[JSON の記入例](references/X品书巡查.md) に従って候補とアクセス記録を作成してください。新しい画像の OCR には追加の依存関係が必要です。
- `publish` は確認記録、画像の日付照合、進捗を更新します。対象日の主要なお品書きだけを収集済みとして数えます。JSON の相対パスは作業ディレクトリが基準です。

```sh
python -m pip install -r requirements-ocr.txt
python -B -X utf8 scripts/comiket.py --root ../comiket-work publish --media candidates.json --visits visits.json
python -B -X utf8 scripts/comiket.py --root ../comiket-work progress
```

Melonbooks は CSV、ブックマーク、両方のいずれかを選択できます。同じ表紙でも各商品のリンクを残します。オンライン処理には年齢確認が伴います。[利用条件とコマンド](references/Melonbooks巡查.md) をご確認ください。保存済みのデータが揃っていれば、以下で更新内容をオフラインで確認できます。

```sh
python -B -X utf8 scripts/comiket.py --root ../comiket-work melon both --replay
```

## ビルドとライセンス

ソースから `python -B -X utf8 build.py` を実行すると、展開した ZIP で 8 種類の HTML とリンクを確認し、`dist/` に配布用 ZIP と SHA-256 を出力します。GitHub Actions は Windows と Linux でテストします。`v1.0.0` 形式のタグでリリースを作成します。

利用権限のある資料をお使いください。CSV、ブックマーク、ログイン情報、カタログ、画像、画像を埋め込んだ HTML はリポジトリの外で管理してください。本ツールは非公式です。独自のコードと文書には [MIT](LICENSE) を適用します。第三者の素材については [NOTICE](NOTICE.md) をご覧ください。
