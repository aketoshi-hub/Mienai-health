# 毎朝の記事追加の手順（定期実行用）

毎朝の定期実行で Claude が行う作業の手順書です。1回で **3本** 追加します。

## 1. 記事を選ぶ
- サイトのコンセプト：「セレクトした、今あなたに必要なヒーリング情報」。ジャンルは 健康・美容・不思議 の3つ。**一番の軸は気**
- テーマ：気功・中医学・漢方・レイキ・音や周波数・量子力学の観点から見た波動・引き寄せの法則・宇宙の法則・インド哲学・脳科学・マインドフルネス・リトリート・日本のリトリートイベント・世界のイベント・八ヶ岳のヒーリング事情・代替療法・ヴィーガン菜食・食事療法・ケイシー療法 など。面白い記事を選ぶ
- 3本のうち、なるべく1本は気にまつわるもの（気功・中医学・漢方・レイキ・太極拳など）にする
- 3本のうち、少なくとも1本は日本、1本は海外の情報にする。動画（YouTube）を1本入れてもよい（その場合は `data/videos.json` に追加）
- `data/articles.json` と `data/videos.json` の `src` / `id` と重複しないこと
- 信頼できる発信元を優先（公的機関、大学、学術誌、公式サイト、自治体、報道機関、主催団体）。商品の宣伝ページは避ける
- リンクカード画像（og:image）のある記事を優先する
- 元のページを実際に開いて読む。検索結果の抜粋だけで書かない

## 2. 記事を書く（`data/articles.json` の先頭に追加）
- 既存の記事と同じ項目：`id`（英小文字とハイフン）、`region`（`jp` / `intl`）、`cat`、`genre`（`健康` / `美容` / `不思議`）、`ev`（`data/evidence-levels.json` のキー）、`date`（今日）、`t`、`lead`、`sections`、`src`、`srcName`、`lang`、`srcDate`、`entities`、`sourceOgImage`（元ページの og:image。不明なら null）。動画にも `genre` を入れる
- 海外の記事は日本語でまとめ直す。数字や研究の中身は元のページに書いてあることだけ
- 表現の決まり：「治る」「効く」「若返る」など効果を言い切らない。研究の段階（まだ分かっていないこと）を書く。健康の話では「人によって感じ方は違う」趣旨を、毎回違う言い方で添える。宗教的な言い方はしない
- `entities` は任意（予備の Wikimedia 写真探しに使う）

## 3. 画像を集める
- 変更を main に commit・push すると、GitHub Actions の「画像を集める」（`find-images.yml`）が自動で動く
  - 記事：元サイトがSNS共有用に用意しているリンクカード画像（og:image）を、加工せずに使う（`scripts/fetch_source_images.py`）。本文の写真は使わない
  - 動画：YouTube の公式サムネイルをそのまま使う
  - リンクカード画像がない記事は、サイトが記事の題材に合わせて描くイメージ画像になる。題材を自動で選べないときは記事データに `art`（herb / flow / sound / forest / mind / points / globe / star）を入れてよい
- 10分ほど待ってから pull する（Actions が「画像を更新」という commit を push する）
- 一般公開サイト https://mienai-health.pages.dev （Cloudflare Pages）は main への push で自動的に作り直される（ビルドコマンド `python3 scripts/build.py --public`）。記事ごとのページ `/articles/<id>/`・動画 `/videos/<id>/`・sitemap.xml も自動で増える
- 記事の `id` は公開URLになるので、英小文字・数字・ハイフンだけにし、あとから変えない
- pull したら、新しく入った画像（`images/src/<id>.jpg`）を実際に開いて見る。サイト共通のロゴや大学の看板画像など、記事と関係ない画像だったら、`data/source-images.json` のその記事を `"ok": false`、`"manualBlock": true`、`reason` 付きにして画像ファイルを消す（`manualBlock` があると次の実行で取り直さない）

## 4. 見せる用のページを更新する
- `python scripts/build.py` で `dist/index.html` を作る
- Artifact ツールで https://claude.ai/artifact/GwwQApfx7HBnWnoD3G2Ker を `read` してから、`dist/index.html` をその `url` に publish する

## 5. 報告
- 追加した3本のタイトル、写真が入ったかどうか、確認待ちの画像があればその件数を短く報告する
- 失敗した手順があれば、何が失敗したかをそのまま書く
