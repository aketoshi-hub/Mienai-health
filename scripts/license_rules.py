"""画像ライセンスの判定ルール。

ネットワークに触れない純粋な関数だけを置く。判定の考え方は README の「画像の方針」を参照。
- 自動で載せてよいのは、パブリックドメイン / CC0 / CC BY / CC BY-SA / CC BY-ND（改変しない表示のみ）
- 非営利限定（NC）、GFDL のみ、ライセンス不明、フェアユース等は除外
- 肖像権・商標などの注意書き（Restrictions）があるものは「確認待ち」
"""
from __future__ import annotations

import html
import re

AUTO = "auto"        # 自動で公開してよい
PENDING = "pending"  # 人の確認待ち
REJECT = "reject"    # 使わない


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def classify_license(short_name: str | None) -> dict:
    """ライセンス名（Commons の LicenseShortName など）から種類を判定する。

    返り値: {"family": str, "decision": AUTO|REJECT, "noDerivatives": bool, "shareAlike": bool, "reason": str}
    """
    name = (short_name or "").strip()
    n = name.lower().replace("_", " ")

    def out(family, decision, reason, nd=False, sa=False):
        return {"family": family, "decision": decision, "noDerivatives": nd, "shareAlike": sa, "reason": reason}

    if not n:
        return out("unknown", REJECT, "ライセンス表示なし")
    if "fair use" in n or "non-free" in n or "all rights reserved" in n or "copyrighted" == n:
        return out("nonfree", REJECT, "自由利用のライセンスではない")
    if re.search(r"\bnc\b", n) or "noncommercial" in n or "non-commercial" in n:
        return out("nc", REJECT, "非営利限定のため商用運営に使えない")
    if n in ("cc0", "cc0 1.0", "cc-zero") or n.startswith("cc0"):
        return out("cc0", AUTO, "CC0")
    if n.startswith("public domain") or n == "pd" or n.startswith("pd-") or n.startswith("pdm"):
        return out("pd", AUTO, "パブリックドメイン")
    m = re.match(r"^cc[ -]by(?P<rest>[ -](sa|nd))?([ -]\d(\.\d)?)?", n)
    if m:
        rest = (m.group("rest") or "").strip(" -")
        if rest == "sa":
            return out("cc-by-sa", AUTO, "CC BY-SA（クレジット表示と継承条件の明記が必要）", sa=True)
        if rest == "nd":
            return out("cc-by-nd", AUTO, "CC BY-ND（切り抜きなどの改変をしない）", nd=True)
        return out("cc-by", AUTO, "CC BY（クレジット表示が必要）")
    if n.startswith("gfdl"):
        return out("gfdl", REJECT, "GFDL のみはライセンス全文の掲載が必要で扱いにくい")
    return out("other", REJECT, f"判定できないライセンス: {name}")


def decide(license_info: dict, *, restrictions: str | None, entity_verified: bool, entity_type: str) -> tuple[str, str]:
    """画像を自動公開してよいかを決める。返り値は (判定, 理由)。"""
    if license_info["decision"] == REJECT:
        return REJECT, license_info["reason"]
    if restrictions and restrictions.strip():
        return PENDING, f"注意書きあり（{restrictions.strip()}）のため人が確認する"
    if not entity_verified:
        return PENDING, "記事の対象と同一か、自動では確認できなかった"
    if entity_type not in ("person", "place", "org"):
        return PENDING, "人物・施設・組織以外の画像は、記事との関連を人が確認する"
    return AUTO, license_info["reason"]


def credit_line(record: dict) -> str:
    """記事ページに表示するクレジット文を作る。"""
    parts = []
    if record.get("author"):
        parts.append(f"写真：{record['author']}")
    lic = record.get("licenseName")
    if lic:
        parts.append(lic)
    parts.append("出典：" + record.get("sourceSite", "Wikimedia Commons"))
    if record.get("modified"):
        parts.append("トリミングあり")
    return " ／ ".join(parts)
