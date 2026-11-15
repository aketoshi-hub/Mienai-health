"""data/ と images/ から、見せる用の1枚のHTML（dist/index.html）を作る。

- 画像は元記事のリンクカード画像（og:image）・YouTube 公式サムネイル（data/source-images.json）を優先し、
  なければ Wikimedia Commons でライセンス確認できた画像（data/images.json の approved）を使う
- --public を付けると一般公開用の public/index.html を作る（画像は元のURLをそのまま表示）
- 画像はファイルの中に埋め込む（Claude のページは外部画像を読めないため）
- 記事ページには画像ごとのクレジットを表示する
"""
from __future__ import annotations

import base64
import io
import json
import mimetypes
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from license_rules import credit_line  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def encode_image(path: Path, max_width: int = 800) -> str:
    """ページを軽くするため、幅800pxに縮小してJPEGで埋め込む（Pillowがなければそのまま）。"""
    try:
        from PIL import Image
    except ImportError:
        mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
        return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
    im = Image.open(path)
    im = im.convert("RGB")
    if im.width > max_width:
        im = im.resize((max_width, round(im.height * max_width / im.width)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=78, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def load(name):
    return json.loads((ROOT / "data" / name).read_text())


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--public", action="store_true", help="一般公開用（public/index.html）。画像は元のURLを表示する")
    public = ap.parse_args().public
    articles = load("articles.json")
    videos = load("videos.json")
    ev = load("evidence-levels.json")
    images = load("images.json")

    chosen = {}
    for r in images:
        if r.get("status") != "approved" or not r.get("file"):
            continue
        if r["articleId"] in chosen:
            continue
        # 記事の主役（entities の並び順で先に来るもの）を優先するため、最初の1枚だけ使う
        chosen[r["articleId"]] = r

    src_path = ROOT / "data" / "source-images.json"
    src_images = json.loads(src_path.read_text()) if src_path.exists() else {}

    def attach(item):
        item.pop("sourceOgImage", None)
        item.pop("entities", None)
        s = src_images.get(item["id"])
        r = chosen.get(item["id"])
        if s and s.get("ok") and s.get("ogCard") and (public or (ROOT / s["file"]).exists()):
            # 元記事のリンクカード画像（og:image）／YouTube の公式サムネイル。加工なし
            # 一般公開ページは元のURLをそのまま表示、Claude の見せるページは埋め込み（外部画像を読めないため）
            item["img"] = s["imageUrl"] if public else encode_image(ROOT / s["file"], max_width=1000)
            if s["kind"] == "video":
                item["imgCredit"] = f"サムネイル：YouTube（{item.get('ch', '')}）"
            else:
                item["imgCredit"] = f"画像：{item.get('srcName', '元記事')} のリンクカード画像"
            item["imgCaption"] = None
            item["imgNd"] = s["kind"] != "video"  # 記事の画像は切り取らずに全体を表示
            item["imgSource"] = s.get("sourcePageUrl")
            item["imgLicenseUrl"] = None
        elif r and not public:
            path = ROOT / r["file"]
            item["img"] = encode_image(path)
            item["imgCredit"] = credit_line(r)
            item["imgCaption"] = r.get("caption")
            item["imgNd"] = bool(r.get("noDerivatives"))
            item["imgSource"] = r.get("sourcePageUrl")
            item["imgLicenseUrl"] = r.get("licenseUrl")
        else:
            item["img"] = None

    for item in articles + videos:
        attach(item)

    data = (
        f"const EV = {json.dumps(ev, ensure_ascii=False)};\n"
        f"const ARTICLES = {json.dumps(articles, ensure_ascii=False)};\n"
        f"const VIDEOS = {json.dumps(videos, ensure_ascii=False)};\n"
    )
    tpl = (ROOT / "site" / "template.html").read_text()
    out = tpl.replace("/*__DATA__*/", data)
    if public:
        out = out.replace('<meta name="referrer" content="no-referrer">\n', "")
        out = out.replace('<meta name="robots" content="noindex,nofollow,noimageindex">\n', "")
        out = out.replace(' referrerpolicy="no-referrer"', "")
        out = re.sub(r'<div class="notice">.*?</div></div>\n', "", out)
        out = ('<!doctype html>\n<html lang="ja">\n<head>\n<meta charset="utf-8">\n'
               '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
               '<meta name="description" content="セレクトした、今あなたに必要なヒーリング情報。気を軸に、健康・美容・不思議の情報を世界と日本から。">\n'
               '</head>\n<body>\n' + out + '\n</body>\n</html>\n')
        dest = ROOT / "public" / "index.html"
    else:
        dest = ROOT / "dist" / "index.html"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(out)
    print(f"{dest.relative_to(ROOT)} を作成（記事 {len(articles)}、動画 {len(videos)}、画像つき {sum(1 for x in articles + videos if x.get('img'))}）")


if __name__ == "__main__":
    main()
