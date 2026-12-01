"""一般公開用のサイト（public/）を書き出す。build.py --public から呼ばれる。

- 記事・動画・一覧・このサイトについて、それぞれに本当のURLのページを作る
  /articles/<id>/ /videos/<id>/ /japan/ /world/ /ki/ /videos/ /about/ /
- 各ページの HTML には、JavaScript を読む前から本文・title・説明・canonical・OGP が入っている
  （ページの中身はテンプレートの表示用 JavaScript を Node で実行して作る。見た目は試作ページと同じ）
- robots.txt / sitemap.xml / 404.html も作る
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path

NODE_STUBS = """
const __view = {innerHTML: ""};
var location = {hash: "", pathname: "/", replace(){}};
var window = {addEventListener(){}, scrollTo(){}};
var document = {getElementById(){ return __view; }, querySelectorAll(){ return []; }};
"""

NODE_DUMP = """
;(() => {
  const out = {
    home: home(), ki: kiPage(), cancer: (catFilter="すべて", cancerPage()), japan: (catFilter="すべて", listPage("jp")),
    world: (catFilter="すべて", listPage("intl")), videos: videosPage(), favs: favsPage(), saved: savedPage(), about: aboutPage(),
    a: {}, v: {}, img: {}, t: Object.fromEntries(Object.keys(THEMES).map(k=>[k, themePage(k)]))
  };
  for (const a of ARTICLES) { out.a[a.id] = articlePage(a); out.img[a.id] = a.img; }
  for (const v of VIDEOS) { out.v[v.id] = videoPage(v); out.img[v.id] = v.img; }
  require("fs").writeFileSync(process.env.OUT_JSON, JSON.stringify(out));
})();
"""

NAV = {"home": "/", "ki": "/ki/", "cancer": "/cancer/", "japan": "/japan/", "world": "/world/", "videos": "/videos/", "favs": "/favs/", "saved": "/saved/", "about": "/about/"}


def prerender(page_html: str) -> dict:
    script = page_html[page_html.rindex("<script>") + len("<script>"):page_html.rindex("</script>")]
    with tempfile.TemporaryDirectory() as d:
        js = Path(d) / "prerender.js"
        out = Path(d) / "out.json"
        js.write_text(NODE_STUBS + script + NODE_DUMP)
        subprocess.run(["node", str(js)], check=True, env={**os.environ, "OUT_JSON": str(out)})
        return json.loads(out.read_text())


def split_shell(page_html: str) -> tuple[str, str]:
    """テンプレートを <head> に入れる部分と <body> の部分に分け、公開用に整える。"""
    s = page_html
    s = s.replace('<meta name="referrer" content="no-referrer">\n', "")
    s = s.replace('<meta name="robots" content="noindex,nofollow,noimageindex">\n', "")
    s = s.replace(' referrerpolicy="no-referrer"', "")
    s = re.sub(r'<div class="notice">.*?</div></div>\n', "", s)
    s = re.sub(r"<title>.*?</title>\n?", "", s)
    i = s.index('<header class="top">')
    head, body = s[:i], s[i:]
    for r, path in NAV.items():
        body = body.replace(f'href="#{r}"', f'href="{path}"')
    return head, body


def page(head: str, body: str, *, title: str, desc: str, url: str, image: str, og_type: str,
         site_name: str, view: str = "", nav: str = "", noindex: bool = False, verify: str = "", ld: dict | None = None) -> str:
    meta = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
        f"<title>{escape(title)}</title>",
        f'<meta name="description" content="{escape(desc)}">',
    ]
    if verify:
        meta.append(f'<meta name="google-site-verification" content="{escape(verify)}">')
    if noindex:
        meta.append('<meta name="robots" content="noindex">')
    else:
        meta += [
            f'<link rel="canonical" href="{escape(url)}">',
            f'<meta property="og:site_name" content="{escape(site_name)}">',
            f'<meta property="og:title" content="{escape(title)}">',
            f'<meta property="og:description" content="{escape(desc)}">',
            f'<meta property="og:image" content="{escape(image)}">',
            f'<meta property="og:url" content="{escape(url)}">',
            f'<meta property="og:type" content="{og_type}">',
            '<meta property="og:locale" content="ja_JP">',
            '<meta name="twitter:card" content="summary_large_image">',
            f'<meta name="twitter:title" content="{escape(title)}">',
            f'<meta name="twitter:description" content="{escape(desc)}">',
            f'<meta name="twitter:image" content="{escape(image)}">',
            f'<link rel="alternate" type="application/rss+xml" title="{escape(site_name)}" href="{escape(FEED_URL[0])}">',
        ]
        if ld:
            meta.append('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace("</", "<\\/") + "</script>")
    b = body.replace('<main id="view"></main>', f'<main id="view">{view}</main>', 1)
    if nav:
        b = b.replace(f'data-r="{nav}">', f'data-r="{nav}" class="on">', 1)
    return ("<!doctype html>\n<html lang=\"ja\">\n<head>\n" + "\n".join(meta) + "\n" + head
            + "</head>\n<body>\n" + b + "\n</body>\n</html>\n")


FEED_URL = [""]


def iso_date(d: str) -> str:
    """記事の日付（日本時間の日付）を、朝7時（JST）の時刻つきにする"""
    return f"{d}T07:00:00+09:00"


def rfc822(d: str) -> str:
    y, m, dd = (int(x) for x in d.split("-"))
    wd = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][__import__("datetime").date(y, m, dd).weekday()]
    mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m - 1]
    return f"{wd}, {dd:02d} {mon} {y} 07:00:00 +0900"


def org(site: dict) -> dict:
    o = {"@type": "Organization", "name": site.get("publisher") or site["operator"], "url": site["url"]}
    return o


def short(text: str, n: int = 120) -> str:
    t = re.sub(r"<[^>]+>", "", text or "").strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def build_public(page_html: str, articles: list, videos: list, site: dict, root: Path) -> None:
    out_dir = root / "public"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir()
    base = site["url"].rstrip("/")
    name = site["name"]
    FEED_URL[0] = f"{base}/feed.xml"
    rendered = prerender(page_html)
    head, body = split_shell(page_html)

    # site/static/ のファイルはそのままサイトのルートに置く（Search Console の確認ファイルなど。消さないこと）
    static_src = root / "site" / "static"
    if static_src.exists():
        for f in static_src.iterdir():
            if f.is_file():
                shutil.copy2(f, out_dir / f.name)
    # 画像がない記事は、ジャンル別のシェア用画像（site/og/）を使う
    og_src = root / "site" / "og"
    if og_src.exists():
        shutil.copytree(og_src, out_dir / "og")

    def og_image(item):
        img = rendered["img"].get(item["id"]) or ""
        if img.startswith("http"):
            return img
        key = "ki" if re.search(r"気|中医|漢方|レイキ|太極", item.get("cat", "")) else {
            "健康": "health", "美容": "beauty", "不思議": "mystery"}.get(item.get("genre"), "site")
        return f"{base}/og/{key}.jpg"

    def write(path: str, html_text: str):
        dest = out_dir / path.strip("/") / "index.html" if path != "/" else out_dir / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(html_text)

    common = dict(site_name=name)
    site_img = f"{base}/og/site.jpg"
    lists = [
        ("/", "home", f"{name}｜{site['tagline']}", site["description"], "website", "home"),
        ("/ki/", "ki", f"気｜{name}", "このサイトの軸、気。気功・中医学・漢方・レイキ・太極拳など、気にまつわる記事と動画。", "website", "ki"),
        ("/cancer/", "cancer", f"がんと民間療法｜{name}", "気功、食事療法、ハーブ、ケイシー療法など、がんと向き合う人のあいだで語られてきた民間療法を世界中から集め、分かっていることと分かっていないことを整理しています。標準治療の代わりではありません。", "website", "cancer"),
        ("/japan/", "japan", f"日本の記事｜{name}", "日本の研究・施設・取り組みを紹介します。", "website", "japan"),
        ("/world/", "world", f"海外の記事｜{name}", "海外のヒーリング情報を、日本語の記事にまとめています。", "website", "world"),
        ("/videos/", "videos", f"動画｜{name}", "世界と日本のYouTubeから、見て楽しめるヒーリングの動画を選んでいます。", "website", "videos"),
        ("/about/", "about", f"このサイトについて｜{name}", f"{name}の考え方、タグの見方、運営者とお問い合わせ先。", "website", "about"),
    ]
    sitemap = []
    newest = max([x["date"] for x in articles + videos] or ["2026-01-01"])
    for path, key, title, desc, typ, nav in lists:
        write(path, page(head, body, title=title, desc=desc, url=base + path, image=site_img,
                         og_type=typ, view=rendered[key], nav=nav,
                         verify=site.get("googleVerification", "") if path == "/" else "", ld=({"@context": "https://schema.org", "@type": "WebSite", "name": name, "url": base + "/", "description": site["description"], "inLanguage": "ja", "publisher": org(site)} if path == "/" else None), **common))
        sitemap.append((base + path, newest))
    # お気に入り（閲覧者のブラウザに保存）：検索には載せない
    write("/saved/", page(head, body, title=f"保存した記事｜{name}", desc=site["description"], url=base + "/saved/",
                         image=site_img, og_type="website", view=rendered["saved"], nav="saved", noindex=True, **common))
    write("/favs/", page(head, body, title=f"いいね｜{name}", desc=site["description"], url=base + "/favs/",
                         image=site_img, og_type="website", view=rendered["favs"], nav="favs", noindex=True, **common))
    def article_ld(a):
        return {
            "@context": "https://schema.org", "@type": "NewsArticle",
            "headline": a["t"][:110], "description": short(a["lead"], 200),
            "image": [og_image(a)], "datePublished": iso_date(a["date"]), "dateModified": iso_date(a["date"]),
            "inLanguage": "ja", "mainEntityOfPage": f"{base}/articles/{a['id']}/",
            "author": {"@type": "Organization", "name": site.get("author") or name, "url": base + "/about/"},
            "publisher": org(site),
            **({"isBasedOn": a["src"]} if a.get("src") else {}),
        }

    themes = json.loads((root / "data" / "themes.json").read_text())
    for k, t in themes.items():
        path = f"/theme/{k}/"
        write(path, page(head, body, title=f"{t['name']}の研究と取り組み まとめ｜{name}", desc=short(t["intro"]), url=base + path,
                         image=f"{base}/og/ki.jpg" if k in ("qigong", "taichi", "kampo") else site_img, og_type="website",
                         view=rendered["t"][k], **common))
        sitemap.append((base + path, newest))
    for a in articles:
        path = f"/articles/{a['id']}/"
        write(path, page(head, body, title=f"{a['t']}｜{name}", desc=short(a["lead"]), url=base + path,
                         image=og_image(a), og_type="article", view=rendered["a"][a["id"]], ld=article_ld(a),
                         nav="japan" if a["region"] == "jp" else "world", **common))
        sitemap.append((base + path, a["date"]))
    for v in videos:
        path = f"/videos/{v['id']}/"
        write(path, page(head, body, title=f"{v['t']}｜{name}", desc=short(v["note"]), url=base + path,
                         image=og_image(v), og_type="article", view=rendered["v"][v["id"]], nav="videos", **common))
        sitemap.append((base + path, v["date"]))

    # 404：存在しないURLはトップページではなく 404 を返す（Cloudflare Pages は 404.html を使う）
    nf = ('<div class="in"><div class="art"><h1>ページが見つかりません</h1>'
          '<p class="lead">お探しのページは移動したか、削除された可能性があります。</p>'
          '<a class="btn" href="/">トップページへ</a></div></div>')
    nf_page = page(head, body, title=f"ページが見つかりません｜{name}", desc=site["description"], url=base + "/404",
                   image=site_img, og_type="website", view=nf, noindex=True, **common)
    # 404 ページでは表示用 JavaScript を動かさない（トップページの中身に書き換わらないように）
    nf_page = nf_page[: nf_page.rindex("<script>")] + nf_page[nf_page.rindex("</script>") + len("</script>"):]
    (out_dir / "404.html").write_text(nf_page)

    # RSS：新しい記事30本。ニュースアプリやRSSリーダーがここから記事を拾う
    items = []
    for a in sorted(articles, key=lambda x: x["date"], reverse=True)[:30]:
        u = f"{base}/articles/{a['id']}/"
        items.append(f"<item><title>{escape(a['t'])}</title><link>{u}</link><guid isPermaLink=\"true\">{u}</guid>"
                     f"<pubDate>{rfc822(a['date'])}</pubDate><description>{escape(short(a['lead'], 300))}</description></item>")
    (out_dir / "feed.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
        f"<title>{escape(name)}</title><link>{base}/</link><description>{escape(site['description'])}</description>"
        f'<language>ja</language><atom:link href="{base}/feed.xml" rel="self" type="application/rss+xml"/>'
        + (f"<lastBuildDate>{rfc822(newest)}</lastBuildDate>" if newest else "") + "".join(items) + "</channel></rss>\n")

    # SNS自動投稿用のRSS（Metricoolが読む）。Xの文字数に収まるよう、本文は「見出し＋リードの1文目」を100字以内に
    def social_text(a):
        text = a["t"]
        first = a["lead"].split("。")[0] + "。" if "。" in a["lead"] else ""
        if first and len(text) + 1 + len(first) <= 100:
            text = f"{text}\n{first}"
        return text
    sitems = []
    for a in sorted(articles, key=lambda x: x["date"], reverse=True)[:30]:
        u = f"{base}/articles/{a['id']}/"
        sitems.append(f"<item><title>{escape(a['t'])}</title><link>{u}</link><guid isPermaLink=\"true\">{u}</guid>"
                      f"<pubDate>{rfc822(a['date'])}</pubDate><description>{escape(social_text(a))}</description></item>")
    (out_dir / "social.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
        f"<title>{escape(name)}</title><link>{base}/</link><description>{escape(site['description'])}</description>"
        "<language>ja</language>" + "".join(sitems) + "</channel></rss>\n")

    (out_dir / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n")
    urls = "\n".join(f"  <url><loc>{escape(u)}</loc><lastmod>{d}</lastmod></url>" for u, d in sitemap)
    (out_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "\n</urlset>\n")
