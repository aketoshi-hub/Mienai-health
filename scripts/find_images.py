"""記事に登場する人物・施設・組織の画像を、ライセンスを確認しながら探す。

使い方:
    python scripts/find_images.py                 # 全記事
    python scripts/find_images.py --ids a,b,c     # 指定した記事だけ（テスト用）
    python scripts/find_images.py --dry-run       # 保存せず結果だけ表示

流れ:
 1. 記事の entities（人物・施設・組織・テーマ）を読む
 2. Wikidata で候補を探し、所属・所在地・種類が記事と一致するか確かめる
 3. 一致した項目に登録された画像（P18）を Wikimedia Commons で調べ、ライセンスを判定する
 4. 自動公開OK／確認待ちの画像だけ images/ に保存し、data/images.json に権利の記録を残す
画像が見つからなくても、記事の公開は止めない（画像なしカードになるだけ）。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from license_rules import AUTO, PENDING, REJECT, classify_license, decide, strip_html  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ARTICLES = ROOT / "data" / "articles.json"
IMAGES = ROOT / "data" / "images.json"
IMAGE_DIR = ROOT / "images"
UA = "mienai-health-image-bot/0.1 (license-checked image lookup)"
WD_API = "https://www.wikidata.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"

HUMAN = "Q5"
AFFILIATION_PROPS = ["P108", "P1416", "P69", "P463"]  # 雇用者、所属、出身校、会員
LOCATION_PROPS = ["P131", "P17", "P159", "P276"]      # 所在地、国、本部所在地、場所
KIND_JA = {"person": "人物", "place": "場所", "org": "組織", "topic": "テーマ"}


_last_call = [0.0]
MIN_INTERVAL = 1.5  # Wikimedia への負荷を抑えるため、リクエストの間を空ける


def _throttle() -> None:
    wait = MIN_INTERVAL - (time.monotonic() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.monotonic()


def get_json(url: str, params: dict) -> dict:
    q = urllib.parse.urlencode({**params, "format": "json"})
    req = urllib.request.Request(f"{url}?{q}", headers={"User-Agent": UA})
    for attempt in range(6):
        _throttle()
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
            if isinstance(data, dict) and data.get("error"):
                # API がエラーを返したときは「見つからない」と区別して失敗として扱う
                raise RuntimeError(f"APIエラー: {data['error'].get('code')} {data['error'].get('info', '')}")
            return data
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 5:
                raise
            retry_after = e.headers.get("Retry-After")
            wait = int(retry_after) if retry_after and retry_after.isdigit() else 5 * (attempt + 1)
            print(f"  混雑のため {wait} 秒待って再試行（{e.code}）", file=sys.stderr)
            time.sleep(min(wait, 60))
        except urllib.error.URLError as e:
            if attempt == 5:
                raise
            print(f"  通信エラーのため再試行: {e}", file=sys.stderr)
            time.sleep(5 * (attempt + 1))
    return {}


def wd_search(text: str, lang: str) -> list[str]:
    d = get_json(WD_API, {"action": "wbsearchentities", "search": text, "language": lang, "uselang": lang, "limit": 5, "type": "item"})
    return [x["id"] for x in d.get("search", [])]


def wd_entities(ids: list[str]) -> dict:
    if not ids:
        return {}
    d = get_json(WD_API, {"action": "wbgetentities", "ids": "|".join(ids[:50]), "props": "labels|descriptions|claims|aliases", "languages": "ja|en"})
    return d.get("entities", {})


def claim_ids(ent: dict, prop: str) -> list[str]:
    out = []
    for c in ent.get("claims", {}).get(prop, []):
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(v, dict) and v.get("id"):
            out.append(v["id"])
    return out


def claim_string(ent: dict, prop: str) -> str | None:
    for c in ent.get("claims", {}).get(prop, []):
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(v, str):
            return v
    return None


def texts(ent: dict) -> list[str]:
    out = []
    for key in ("labels", "descriptions"):
        for v in ent.get(key, {}).values():
            out.append(v["value"])
    for vs in ent.get("aliases", {}).values():
        out += [v["value"] for v in vs]
    return out


def has_keyword(strings: list[str], keywords: list[str]) -> str | None:
    for s in strings:
        for k in keywords:
            if k and k.lower() in s.lower():
                return k
    return None


def verify(entity: dict, qid: str, ent: dict) -> tuple[bool, str]:
    """Wikidata の項目が記事の対象と同じかを確かめる。返り値は (一致, 根拠)。"""
    names = [entity.get("name", ""), entity.get("nameEn", "")]
    own = texts(ent)
    label_match = any(n and any(n.lower() == t.lower() for t in own) for n in names)
    t = entity["type"]

    if t == "person":
        if HUMAN not in claim_ids(ent, "P31"):
            return False, "人物の項目ではない"
        if not label_match:
            return False, "氏名が一致しない"
        kw = entity.get("affiliation", [])
        rel_ids = [i for p in AFFILIATION_PROPS for i in claim_ids(ent, p)]
        rel = wd_entities(rel_ids)
        hit = has_keyword([s for e in rel.values() for s in texts(e)] + own, kw)
        if hit:
            return True, f"氏名と所属（{hit}）が一致"
        return False, "所属を確認できない"

    if not label_match:
        return False, "名称が一致しない"
    kw = entity.get("location", [])
    if not kw:
        return True, "名称が完全一致（所在地の指定なし）"
    rel_ids = [i for p in LOCATION_PROPS for i in claim_ids(ent, p)]
    rel = wd_entities(rel_ids)
    hit = has_keyword([s for e in rel.values() for s in texts(e)] + own, kw)
    if hit:
        return True, f"名称と所在地（{hit}）が一致"
    return False, "所在地を確認できない"


_entity_cache: dict = {}


def find_entity(entity: dict) -> tuple[str | None, dict | None, str]:
    key = (entity["type"], entity.get("name"), entity.get("nameEn"))
    if key not in _entity_cache:
        _entity_cache[key] = _find_entity(entity)
    return _entity_cache[key]


def _find_entity(entity: dict) -> tuple[str | None, dict | None, str]:
    cand = []
    for text, lang in ((entity.get("nameEn"), "en"), (entity.get("name"), "ja")):
        if text:
            cand += [c for c in wd_search(text, lang) if c not in cand]
    ents = wd_entities(cand)
    matches = []
    reasons = []
    for qid in cand:
        ent = ents.get(qid)
        if not ent:
            continue
        ok, why = verify(entity, qid, ent)
        reasons.append(f"{qid}: {why}")
        if ok:
            matches.append((qid, ent, why))
    if len(matches) == 1:
        return matches[0][0], matches[0][1], matches[0][2]
    if len(matches) > 1:
        return None, None, "一致する候補が複数あり（同名の可能性）: " + ", ".join(m[0] for m in matches)
    return None, None, "一致する項目なし" + (f"（{'; '.join(reasons[:3])}）" if reasons else "")


def commons_info(filename: str) -> dict | None:
    d = get_json(COMMONS_API, {"action": "query", "titles": f"File:{filename}", "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 1200})
    for page in d.get("query", {}).get("pages", {}).values():
        ii = (page.get("imageinfo") or [None])[0]
        if ii:
            return ii
    return None


def download(url: str, path: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    _throttle()
    with urllib.request.urlopen(req, timeout=60) as r:
        path.write_bytes(r.read())


def run(ids: set[str] | None, dry: bool) -> list[dict]:
    articles = json.loads(ARTICLES.read_text()) + json.loads((ROOT / "data" / "videos.json").read_text())
    records = json.loads(IMAGES.read_text()) if IMAGES.exists() else []
    known = {(r["articleId"], r["sourcePageUrl"]) for r in records}
    done = {(r["articleId"], r["entity"]["name"]) for r in records}  # 調べ済みの人物・施設は飛ばす
    checks_path = ROOT / "data" / "entity-checks.json"
    checks = json.loads(checks_path.read_text()) if checks_path.exists() else {}
    today = datetime.now(timezone.utc).date()

    def recently_checked(item_id: str, name: str) -> bool:
        d = checks.get(f"{item_id}|{name}")
        return bool(d) and (today - datetime.fromisoformat(d).date()).days < 30

    def mark_checked(item_id: str, name: str) -> None:
        checks[f"{item_id}|{name}"] = today.isoformat()
        if not dry:
            checks_path.write_text(json.dumps(checks, ensure_ascii=False, indent=2, sort_keys=True) + "\n")

    def save() -> None:
        if not dry:
            IMAGES.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report = []
    for a in articles:
        if ids and a["id"] not in ids:
            continue
        print(f"■ {a['id']}  {a.get('t')}")
        for i, entity in enumerate(a.get("entities", [])):
            label = f"{entity['type']}:{entity.get('name')}"
            if (a["id"], entity.get("name")) in done or recently_checked(a["id"], entity.get("name")):
                continue  # 写真が見つからなかった対象は30日間は調べ直さない
            try:
                qid, ent, why = find_entity(entity)
            except Exception as e:
                print(f"  {label} → 検索に失敗（{e}）。画像なしで続行")
                report.append({"articleId": a["id"], "entity": label, "result": "error", "reason": str(e)})
                continue
            if not qid:
                print(f"  {label} → 使わない: {why}")
                report.append({"articleId": a["id"], "entity": label, "result": "no-entity", "reason": why})
                mark_checked(a["id"], entity.get("name"))
                continue
            filename = claim_string(ent, "P18")
            if not filename:
                print(f"  {label} → {qid} に画像の登録なし")
                report.append({"articleId": a["id"], "entity": label, "wikidata": qid, "result": "no-image", "reason": why})
                mark_checked(a["id"], entity.get("name"))
                continue
            try:
                info = commons_info(filename)
            except Exception as e:
                print(f"  {label} → 画像情報の取得に失敗（{e}）。画像なしで続行")
                report.append({"articleId": a["id"], "entity": label, "wikidata": qid, "result": "error", "reason": str(e)})
                continue
            if not info:
                report.append({"articleId": a["id"], "entity": label, "wikidata": qid, "result": "no-image", "reason": "Commonsで見つからない"})
                continue
            meta = info.get("extmetadata", {})
            m = lambda k: (meta.get(k) or {}).get("value")  # noqa: E731
            lic = classify_license(m("LicenseShortName"))
            decision, dreason = decide(lic, restrictions=m("Restrictions"), entity_verified=True, entity_type=entity["type"])
            page_url = info.get("descriptionurl")
            rec = {
                "articleId": a["id"],
                "entity": {"type": entity["type"], "name": entity.get("name"), "wikidata": qid, "verifiedBy": why},
                "imageUrl": info.get("thumburl") or info.get("url"),
                "sourcePageUrl": page_url,
                "sourceSite": "Wikimedia Commons",
                "author": strip_html(m("Artist")) or None,
                "credit": strip_html(m("Credit")) or None,
                "licenseName": m("LicenseShortName"),
                "licenseUrl": m("LicenseUrl"),
                "licenseFamily": lic["family"],
                "noDerivatives": lic["noDerivatives"],
                "modified": not lic["noDerivatives"],  # ND 以外は表示時に枠に合わせて切り抜く
                "checkedAt": now,
                "evidence": page_url,
                "status": {AUTO: "approved", PENDING: "pending", REJECT: "rejected"}[decision],
                "statusReason": dreason,
                "decidedBy": "auto",
                "caption": f"{entity.get('name')}（記事に登場する{KIND_JA[entity['type']]}）",
                "file": None,
            }
            print(f"  {label} → {qid} / {rec['licenseName']} / {rec['status']}（{dreason}）")
            report.append({"articleId": a["id"], "entity": label, "wikidata": qid, "result": rec["status"], "license": rec["licenseName"], "reason": dreason, "page": page_url})
            if (a["id"], page_url) in known or dry:
                continue
            if decision != REJECT:
                ext = Path(urllib.parse.urlparse(rec["imageUrl"]).path).suffix.lower() or ".jpg"
                path = IMAGE_DIR / f"{a['id']}-{i}{ext}"
                try:
                    download(rec["imageUrl"], path)
                    rec["file"] = str(path.relative_to(ROOT))
                except Exception as e:
                    rec["status"], rec["statusReason"] = "pending", f"画像の保存に失敗（{e}）"
            records.append(rec)
            known.add((a["id"], page_url))
            save()  # 途中で止まっても、それまでの結果を残す
            time.sleep(1)  # Wikimedia への負荷を抑える
    if not dry:
        IMAGES.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n")
        (ROOT / "data" / "last-image-run.json").write_text(json.dumps({"ranAt": now, "report": report}, ensure_ascii=False, indent=2) + "\n")
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", help="カンマ区切りの記事ID")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    ids = set(args.ids.split(",")) if args.ids else None
    IMAGE_DIR.mkdir(exist_ok=True)
    run(ids, args.dry_run)


if __name__ == "__main__":
    main()
