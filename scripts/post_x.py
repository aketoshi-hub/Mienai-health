"""新しく追加された記事を X に投稿する（GitHub Actions から呼ぶ）。

使い方: python3 scripts/post_x.py <前のコミット>
- 前のコミットの data/articles.json と今の data/articles.json を比べ、増えた記事だけ投稿する
- 鍵は環境変数 X_API_KEY / X_API_SECRET / X_ACCESS_TOKEN / X_ACCESS_SECRET（GitHub の Secrets）。なければ何もしない
- 費用（リンク付き1本0.2ドル）を抑えるため、増えた記事をまとめて1投稿にする
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_POSTS = 5


def weight(s: str) -> int:
    # X の文字数：日本語などは2、英数字は1、URLは23
    return sum(1 if ord(c) < 0x1100 else 2 for c in s)


def make_text(a: dict, base: str, tag: str) -> str:
    url = f"{base}/articles/{a['id']}/"
    t = a["t"].strip()
    budget = 280 - 23 - weight(tag) - 4
    if weight(t) > budget:
        while weight(t + "…") > budget:
            t = t[:-1]
        t += "…"
    return f"{t}\n{tag}\n{url}" if tag else f"{t}\n{url}"


def oauth_header(method: str, url: str) -> str:
    k, ks = os.environ["X_API_KEY"], os.environ["X_API_SECRET"]
    t, ts = os.environ["X_ACCESS_TOKEN"], os.environ["X_ACCESS_SECRET"]
    p = {
        "oauth_consumer_key": k, "oauth_nonce": secrets.token_hex(16), "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": str(int(time.time())), "oauth_token": t, "oauth_version": "1.0",
    }
    q = lambda s: urllib.parse.quote(s, safe="~")
    base = "&".join([method, q(url), q("&".join(f"{q(a)}={q(b)}" for a, b in sorted(p.items())))])
    key = f"{q(ks)}&{q(ts)}".encode()
    p["oauth_signature"] = base64.b64encode(hmac.new(key, base.encode(), hashlib.sha1).digest()).decode()
    return "OAuth " + ", ".join(f'{q(a)}="{q(b)}"' for a, b in sorted(p.items()))


def post(text: str) -> None:
    url = "https://api.x.com/2/tweets"
    req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(), method="POST",
                                 headers={"Authorization": oauth_header("POST", url), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print("posted", r.status, json.loads(r.read()).get("data", {}).get("id"))


def main() -> None:
    if not all(os.environ.get(k) for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET")):
        print("X の鍵が未設定なので投稿しません")
        return
    before = sys.argv[1] if len(sys.argv) > 1 else "HEAD~1"
    try:
        old = json.loads(subprocess.run(["git", "show", f"{before}:data/articles.json"], cwd=ROOT,
                                        capture_output=True, text=True, check=True).stdout)
    except subprocess.CalledProcessError:
        old = []
    new = json.loads((ROOT / "data" / "articles.json").read_text())
    seen = {a["id"] for a in old}
    added = [a for a in new if a["id"] not in seen]
    added.sort(key=lambda a: a["date"])
    site = json.loads((ROOT / "data" / "site.json").read_text())
    base = site["url"].rstrip("/")
    tag = site.get("xHashtags", "")
    print(f"新しい記事 {len(added)} 本")
    if not added:
        return
    # 費用を抑えるため、新着をまとめて1投稿（リンクは1本）にする
    items = added[-3:]
    head = "今朝の新着" if len(items) > 1 else "新着記事"
    url = f"{base}/articles/{items[-1]['id']}/" if len(items) == 1 else f"{base}/"
    budget = 280 - 23 - weight(head) - weight(tag) - 6
    per = max(20, budget // len(items) - 3)
    lines = []
    for a in items:
        t = a["t"].strip()
        if weight(t) > per:
            while weight(t + "…") > per:
                t = t[:-1]
            t += "…"
        lines.append("・" + t)
    text = "\n".join([head, *lines] + ([tag] if tag else []) + [url])
    print(text.replace("\n", " / "), weight(text) - weight(url) + 23)
    try:
        post(text)
    except urllib.error.HTTPError as e:
        print("失敗", e.code, e.read()[:300])
        raise

if __name__ == "__main__":
    main()
