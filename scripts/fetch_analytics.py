"""Cloudflare Web Analytics から運営7サイトの日別閲覧数を取る（毎朝 GitHub Actions で実行）。
結果は暗号化して stats/views.json.enc に保存する（数字は運営者だけが見る）。"""
import json, os, urllib.request, datetime as dt

ACCOUNT = "3c25b417b31dc2a2d6cd2fff765dd5d3"
TOKEN = os.environ["CF_ANALYTICS_TOKEN"]
TAGS = {
    "23d7763b111e49a7861039b6410fbcea": "mienai", "e356c8988ad34fcdb5468888c8eabda4": "arch",
    "a4c0c10611c441bc94d5902346e46035": "kiba", "3e41916580be49b9988d26c5d2e03cbf": "michi",
    "e1d293b13c1144b7ac1755c8b88d4b0f": "kominka", "7e2cd1cecf2f4c769d07f732f7db7e06": "inu",
    "f249dc0239f34c26ace171812dd4f786": "akiya",
}
JST = dt.timezone(dt.timedelta(hours=9))

def gql(query, variables):
    req = urllib.request.Request("https://api.cloudflare.com/client/v4/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        j = json.load(r)
    if j.get("errors"):
        raise SystemExit("GraphQL error: " + "; ".join(e.get("message", "") for e in j["errors"]))
    return j["data"]["viewer"]["accounts"][0]["rumPageloadEventsAdaptiveGroups"]

Q = """query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){
 rumPageloadEventsAdaptiveGroups(limit:10000,filter:{datetime_geq:$s,datetime_lt:$e,bot:0}){count sum{visits} dimensions{siteTag}}}}}"""
QR = """query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){
 rumPageloadEventsAdaptiveGroups(limit:2000,filter:{datetime_geq:$s,datetime_lt:$e,bot:0}){sum{visits} dimensions{siteTag refererHost}}}}}"""

QC = """query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){
 rumPageloadEventsAdaptiveGroups(limit:5000,filter:{datetime_geq:$s,datetime_lt:$e,bot:0}){count sum{visits} dimensions{siteTag countryName}}}}}"""

now = dt.datetime.now(JST)
today = now.date()
daily, refs, countries = {}, {}, {}
# 長い期間を一度に問い合わせると間引き推計になるので1日ずつ
for back in range(9, -1, -1):
    d = today - dt.timedelta(days=back)
    s = dt.datetime.combine(d, dt.time(), JST)
    e = min(s + dt.timedelta(days=1), now)
    v = {"a": ACCOUNT, "s": s.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
         "e": e.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")}
    for r in gql(Q, v):
        k = TAGS.get(r["dimensions"]["siteTag"])
        if k:
            daily.setdefault(k, {})[d.isoformat()] = [r["count"], r["sum"]["visits"]]
    for r in gql(QC, v):  # 国別 [PV, 訪問]
        k = TAGS.get(r["dimensions"]["siteTag"])
        if k and r["count"]:
            c = r["dimensions"]["countryName"] or "??"
            countries.setdefault(d.isoformat(), {}).setdefault(k, {})[c] = [r["count"], r["sum"]["visits"]]
    if back in (1, 2):  # 昨日・一昨日の流入元
        for r in gql(QR, v):
            k = TAGS.get(r["dimensions"]["siteTag"])
            if k and r["sum"]["visits"]:
                host = r["dimensions"]["refererHost"] or "(direct)"
                refs.setdefault(d.isoformat(), {}).setdefault(k, {})[host] = r["sum"]["visits"]

out = {"fetched_at": now.isoformat(timespec="minutes"), "days": [(today - dt.timedelta(days=b)).isoformat() for b in range(9, -1, -1)],
       "daily": daily, "referers": refs, "countries": countries}
json.dump(out, open("/tmp/views.json", "w"), ensure_ascii=False)
print("ok", out["fetched_at"], {k: len(v) for k, v in daily.items()})
