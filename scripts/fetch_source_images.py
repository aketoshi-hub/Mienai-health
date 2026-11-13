"""元記事の画像（og:image など）と YouTube のサムネイルを取ってきて images/src/ に保存する。

- 記事：元ページの og:image → twitter:image → 本文の最初の大きな画像 の順に探す
  （記事データに sourceOgImage があればそれを最初に試す）
- 記事の画像は少し寄るように、上下左右を切り落として 16:9 にトリミングする
- 動画：YouTube の実際のサムネイル（maxresdefault → sddefault → hqdefault）。
  黒帯が入る小さいサイズのときだけ黒帯を切り落とす
- 結果は data/source-images.json に記録する。失敗しても止めずに次へ進む
- 取得済みのものは飛ばす（--force で取り直し）

このサイトは一般公開せず、リンクを知っている人だけに見せる前提（Aketoshiさんの判断、2026-11-12）。
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "images" / "src"
RECORDS = ROOT / "data" / "source-images.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
ZOOM = 0.12  # 上下左右それぞれ何割切り落とすか（寄りの強さ）


def fetch(url: str, timeout: int = 25) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,image/avif,image/webp,image/*,*/*;q=0.8",
        "Accept-Language": "ja,en;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.geturl()


class ImgFinder(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta: dict[str, str] = {}
        self.imgs: list[dict] = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key in ("og:image", "og:image:url", "og:image:secure_url", "twitter:image", "twitter:image:src") and a.get("content"):
                self.meta.setdefault(key, a["content"])
        elif tag == "link" and a.get("rel", "").lower() == "image_src" and a.get("href"):
            self.meta.setdefault("image_src", a["href"])
        elif tag == "img":
            src = a.get("src") or a.get("data-src") or a.get("data-original") or ""
            if not src and a.get("srcset"):
                src = a["srcset"].split(",")[-1].strip().split(" ")[0]
            if src and not src.startswith("data:"):
                self.imgs.append({"src": src, "w": a.get("width", ""), "alt": a.get("alt", "")})


SKIP_IMG = re.compile(r"logo|icon|ogimg|og-default|default-og|sprite|avatar|banner|badge|button|spacer|pixel|blank|\.svg", re.I)


def candidates(item: dict) -> list[str]:
    urls = []
    if item.get("sourceOgImage"):
        urls.append(item["sourceOgImage"])
    try:
        body, final = fetch(item["src"])
        p = ImgFinder()
        p.feed(body.decode("utf-8", "replace"))
        for k in ("og:image", "og:image:secure_url", "og:image:url", "twitter:image", "twitter:image:src", "image_src"):
            if k in p.meta:
                urls.append(urllib.parse.urljoin(final, p.meta[k]))
        for im in p.imgs:
            if SKIP_IMG.search(im["src"]):
                continue
            w = re.sub(r"\D", "", im["w"])
            if w and int(w) < 300:
                continue
            urls.append(urllib.parse.urljoin(final, im["src"]))
            if len(urls) > 8:
                break
    except Exception as e:  # noqa: BLE001
        print(f"  元ページを開けませんでした: {e}")
    seen, out = set(), []
    for u in urls:
        if SKIP_IMG.search(u.split("?")[0]) or u.lower().split("?")[0].endswith(".pdf"):
            continue  # ロゴやアイコンは記事の写真ではないので使わない
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def crop_zoom(im, zoom: float = ZOOM, ratio: float = 16 / 9):
    """少し寄ってから 16:9 に切り抜く。縦長の写真は上寄り（顔が入りやすい）で切る。"""
    w, h = im.size
    l, t = int(w * zoom), int(h * zoom)
    im = im.crop((l, t, w - l, h - t))
    w, h = im.size
    if w / h > ratio:
        nw = int(h * ratio)
        x = (w - nw) // 2
        im = im.crop((x, 0, x + nw, h))
    else:
        nh = int(w / ratio)
        y = int((h - nh) * 0.3)
        im = im.crop((0, y, w, y + nh))
    return im


def trim_black_bars(im):
    """hqdefault などの上下の黒帯を切り落とす。"""
    gray = im.convert("L")
    w, h = gray.size
    def dark(y):
        row = [gray.getpixel((x, y)) for x in range(0, w, max(1, w // 40))]
        return max(row) < 24
    top = 0
    while top < h // 4 and dark(top):
        top += 1
    bot = h - 1
    while bot > h * 3 // 4 and dark(bot):
        bot -= 1
    if top > 2 or bot < h - 3:
        im = im.crop((0, top, w, bot + 1))
    return im


def save_jpeg(im, path: Path, max_width: int = 1200):
    im = im.convert("RGB")
    if im.width > max_width:
        im = im.resize((max_width, round(im.height * max_width / im.width)))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, "JPEG", quality=84, optimize=True)


def article_image(item: dict) -> dict:
    from PIL import Image
    for url in candidates(item):
        try:
            data, _ = fetch(url)
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception as e:  # noqa: BLE001
            print(f"  画像を開けませんでした: {url} ({e})")
            continue
        if im.width < 300 or im.height < 160:
            print(f"  小さすぎるので飛ばします: {url} {im.size}")
            continue
        path = OUT_DIR / f"{item['id']}.jpg"
        save_jpeg(crop_zoom(im), path)
        return {"ok": True, "imageUrl": url, "file": str(path.relative_to(ROOT)), "cropped": True}
    return {"ok": False, "reason": "使える画像が見つからない"}


def video_image(vid: str) -> dict:
    from PIL import Image
    for size in ("maxresdefault", "sddefault", "hqdefault"):
        url = f"https://i.ytimg.com/vi/{vid}/{size}.jpg"
        try:
            data, _ = fetch(url)
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception as e:  # noqa: BLE001
            print(f"  {size} なし ({e})")
            continue
        if size == "maxresdefault" and im.width <= 120:  # 存在しないときの灰色の小さい画像
            continue
        if size != "maxresdefault":
            im = trim_black_bars(im)
        path = OUT_DIR / f"yt-{vid}.jpg"
        save_jpeg(im, path)
        return {"ok": True, "imageUrl": url, "file": str(path.relative_to(ROOT)), "cropped": False}
    return {"ok": False, "reason": "サムネイルを取得できない"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default="", help="対象ID（カンマ区切り、空なら全部）")
    ap.add_argument("--force", action="store_true", help="取得済みでも取り直す")
    args = ap.parse_args()
    want = {s.strip() for s in args.ids.split(",") if s.strip()}

    articles = json.loads((ROOT / "data" / "articles.json").read_text())
    videos = json.loads((ROOT / "data" / "videos.json").read_text())
    records = json.loads(RECORDS.read_text()) if RECORDS.exists() else {}

    jobs = [("article", a) for a in articles] + [("video", v) for v in videos]
    got = failed = 0
    for kind, item in jobs:
        iid = item["id"]
        if want and iid not in want:
            continue
        old = records.get(iid)
        if old and old.get("manualBlock"):
            continue  # 人が見て外した画像（ロゴなど）は取り直さない
        if old and old.get("ok") and not args.force and (ROOT / old["file"]).exists():
            continue
        print(f"[{kind}] {iid}")
        try:
            r = article_image(item) if kind == "article" else video_image(iid)
        except Exception as e:  # noqa: BLE001
            r = {"ok": False, "reason": f"エラー: {e}"}
        r.update({"kind": kind, "sourcePageUrl": item.get("src") or f"https://www.youtube.com/watch?v={iid}",
                  "sourceName": item.get("srcName") or item.get("ch"),
                  "checkedAt": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        records[iid] = r
        RECORDS.write_text(json.dumps(records, ensure_ascii=False, indent=1) + "\n")
        print("  →", "OK " + r["file"] if r["ok"] else r["reason"])
        got += r["ok"]
        failed += not r["ok"]
        time.sleep(1)
    print(f"完了：取得 {got}、失敗 {failed}")


if __name__ == "__main__":
    sys.exit(main())
