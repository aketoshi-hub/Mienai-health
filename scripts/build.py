"""data/ と images/ から、見せる用の1枚のHTML（dist/index.html）を作る。

- 画像は元記事の画像・YouTube サムネイル（data/source-images.json）を優先し、
  なければ Wikimedia Commons でライセンス確認できた画像（data/images.json の approved）を使う
- 画像はファイルの中に埋め込む（Claude のページは外部画像を読めないため）
- 記事ページには画像ごとのクレジットを表示する
"""
from __future__ import annotations

import base64
import io
import json
import mimetypes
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
        if s and s.get("ok") and (ROOT / s["file"]).exists():
            # 元記事の画像（トリミング済み）／YouTube の実際のサムネイルを優先する
            item["img"] = encode_image(ROOT / s["file"], max_width=1000)
            if s["kind"] == "video":
                item["imgCredit"] = f"サムネイル：YouTube（{item.get('ch', '')}）"
            else:
                item["imgCredit"] = f"画像：{item.get('srcName', '元記事')}（元記事より・トリミング）"
            item["imgCaption"] = None
            item["imgNd"] = False
            item["imgSource"] = s.get("sourcePageUrl")
            item["imgLicenseUrl"] = None
        elif r:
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
    (ROOT / "dist").mkdir(exist_ok=True)
    (ROOT / "dist" / "index.html").write_text(out)
    print(f"dist/index.html を作成（記事 {len(articles)}、動画 {len(videos)}、画像つき {sum(1 for x in articles + videos if x.get('img'))}）")


if __name__ == "__main__":
    main()
