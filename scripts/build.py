"""data/ と images/ から、見せる用の1枚のHTML（dist/index.html）を作る。

- 画像は「approved（自動公開OK）」か、人が承認した（decidedBy が auto 以外で approved）ものだけを入れる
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

    def attach(item):
        item.pop("sourceOgImage", None)  # 権利未確認の元サイト画像は出力しない
        item.pop("entities", None)
        r = chosen.get(item["id"])
        if r:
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
