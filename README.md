# ミエナイ健康アーカイブ（仮称）

気功・呼吸・音や周波数・波動・森林浴など、目に見えない健康法や施設、取り組みを世界から集める情報サイトの非公開リポジトリです。

## フォルダの中身

| 場所 | 中身 |
| --- | --- |
| `data/articles.json` | 記事（日本／海外の日本語まとめ）。`entities` に記事に登場する人物・施設・組織を書く |
| `data/videos.json` | 紹介する動画 |
| `data/images.json` | 画像1枚ごとの権利の記録（取得元、著作者、ライセンス、確認日時、根拠、状態） |
| `images/` | ライセンスを確認して保存した画像 |
| `scripts/find_images.py` | 画像を探してライセンスを判定する |
| `scripts/license_rules.py` | ライセンスの判定ルール |
| `scripts/build.py` | 見せる用の1枚のHTML（`dist/index.html`）を作る |
| `archive/` | 切り替え前の版のバックアップ（元サイト画像を直接表示していた版。公開には使わない） |

## 画像の方針

- 自動で載せるのは、ライセンスを1枚ずつ確認できた画像だけ（パブリックドメイン、CC0、CC BY、CC BY-SA、CC BY-ND）
- 非営利限定（NC）、ライセンス不明、GFDLのみ、フェアユースは使わない
- 人物写真は、Wikidata で氏名と所属が記事と一致した本人の写真だけを自動で採用。顔認識などAIによる人物特定は使わない
- 肖像権などの注意書きがある画像、人物・施設・組織以外の画像は「確認待ち（pending）」にして、人が確認してから載せる
- 元サイトの画像URLを直接表示しない。著作権法第47条の5は根拠にしない
- 画像が見つからなくても、記事は画像なしで公開する
- CC BY-ND は切り抜かずに全体を表示する。CC BY-SA を切り抜いて表示する場合はクレジットに「トリミングあり」と書く

## 動かし方

GitHub の「Actions」タブ →「画像を探す（ライセンス確認つき）」→「Run workflow」。対象の記事IDを入れずに実行すると全記事が対象。

手元で動かす場合:

```
python -m unittest discover -s tests
python scripts/find_images.py --ids forest-therapy-64 --dry-run
python scripts/build.py
```

## 確認待ちの画像を承認するには

`data/images.json` の該当レコードの `status` を `approved`、`decidedBy` を承認した人の名前に変えて、`scripts/build.py` を実行する。
