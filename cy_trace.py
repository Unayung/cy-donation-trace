#!/usr/bin/env python3
"""
cy_trace.py — 公司 → 關係人 → 政治獻金 全貌追蹤

Given a company name, it:
  1. looks the company up in the 經濟部商工登記 open-data API (GCIS) to get its
     統一編號 (tax ID) and 代表人;
  2. pulls the full 董監事 (directors/supervisors) list, including any
     法人代表 (juristic-person representatives);
  3. cross-references the company AND every related person against the
     監察院政治獻金公開查閱平臺 API (ardata) — both as a 捐贈者 (donor) and,
     for people, as a 擬參選人/收受者 (candidate/recipient).

No browser needed. Both upstreams are public JSON APIs.

Usage:
    python3 cy_trace.py "威爾宣國際事業"
    python3 cy_trace.py "台灣積體電路" --pick 22099131      # disambiguate by 統編
    python3 cy_trace.py "威爾宣國際事業" --full --json out.json
    python3 cy_trace.py --uno 53133113                       # skip name search

Caveats baked into the output:
  * Company donors in ardata carry a donorIdentifier (= their 統編), so company
    hits can be confirmed EXACTLY. Individual-donor rows have NO identifier, so
    a common name (e.g. 陳志明) may collide with unrelated people — treat
    person-as-donor hits as leads, not proof.
"""
import sys, json, time, argparse, ssl, urllib.parse, urllib.request

GCIS = "https://data.gcis.nat.gov.tw/od/data/api"
DS_COMPANY_SEARCH = "6BBA2268-1367-4B42-9CCA-BC17499EBE8C"   # 公司登記基本資料-應用一 (name keyword)
DS_DIRECTORS      = "4E5F7653-1B91-4DDC-99D5-468530FAE396"   # 公司登記董監事資料
ARDATA = "https://ardata.cy.gov.tw/api/v1/search"

# GCIS serves a cert chain that trips strict verification; relax it for that host only.
_GCIS_CTX = ssl.create_default_context()
_GCIS_CTX.check_hostname = False
_GCIS_CTX.verify_mode = ssl.CERT_NONE

UA = "Mozilla/5.0 (cy_trace; political-donation transparency tool)"
COMPANY_SUFFIXES = ["股份有限公司", "有限公司", "商行", "企業社", "工作室", "行號"]

# 身分證字號首碼 → 戶籍登記縣市 (個人捐贈者 donorIdentifier 的第一個字母)
ID_CITY = {
    "A": "臺北市", "B": "臺中市", "C": "基隆市", "D": "臺南市", "E": "高雄市",
    "F": "新北市", "G": "宜蘭縣", "H": "桃園市", "I": "嘉義市", "J": "新竹縣",
    "K": "苗栗縣", "L": "臺中縣", "M": "南投縣", "N": "彰化縣", "O": "新竹市",
    "P": "雲林縣", "Q": "嘉義縣", "R": "臺南縣", "S": "高雄縣", "T": "屏東縣",
    "U": "花蓮縣", "V": "臺東縣", "W": "金門縣", "X": "澎湖縣", "Y": "陽明山",
    "Z": "連江縣",
}


def id_city(identifier):
    """First letter of a (masked) national ID → registration city, else None."""
    if identifier and identifier[0].isalpha():
        return ID_CITY.get(identifier[0].upper())
    return None


def _get(url, ctx=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=40, context=ctx) as r:
        return r.read()


def gcis_search(name):
    flt = f"Company_Name like {name} and Company_Status eq 01"
    url = f"{GCIS}/{DS_COMPANY_SEARCH}?$format=json&$filter={urllib.parse.quote(flt)}&$skip=0&$top=50"
    body = _get(url, _GCIS_CTX)
    return json.loads(body) if body.strip() else []


def gcis_directors(uno):
    flt = f"Business_Accounting_NO eq {uno}"
    url = f"{GCIS}/{DS_DIRECTORS}?$format=json&$filter={urllib.parse.quote(flt)}&$skip=0&$top=500"
    body = _get(url, _GCIS_CTX)
    return json.loads(body) if body.strip() else []


def ardata_query(params, full=False, sample=3, cap=2000, pause=0.25):
    """Return (recordCount, rows). rows = sample only, unless full=True (up to cap)."""
    q = dict(params); q.setdefault("page", 1); q["pageSize"] = 100 if full else max(sample, 3)
    url = f"{ARDATA}?{urllib.parse.urlencode(q)}"
    first = json.loads(_get(url))
    total = first["paging"]["recordCount"]
    rows = list(first["data"])
    if full and total > len(rows):
        pages = min((total + 99) // 100, (cap + 99) // 100)
        for p in range(2, pages + 1):
            q["page"] = p
            time.sleep(pause)
            rows.extend(json.loads(_get(f"{ARDATA}?{urllib.parse.urlencode(q)}"))["data"])
    return total, (rows if full else rows[:sample])


def core_name(name):
    for s in COMPANY_SUFFIXES:
        if name.endswith(s):
            return name[: -len(s)]
    return name


def loc_city(location):
    """Leading 縣/市 token of a registered address, e.g. '臺南市南區…' → '臺南市'."""
    if not location:
        return None
    for i, ch in enumerate(location):
        if ch in "市縣":
            return location[: i + 1]
    return None


def build_targets(company, directors):
    """Produce a de-duplicated list of {kind, label, name, note}."""
    targets, seen = [], set()

    def add(kind, name, note=""):
        key = (kind, name)
        if name and key not in seen:
            seen.add(key)
            targets.append({"kind": kind, "name": name, "note": note})

    add("company", company["Company_Name"], f"統編 {company['Business_Accounting_NO']}")
    add("person", company.get("Responsible_Name", ""), "代表人")
    for d in directors:
        add("person", d.get("Person_Name", ""), d.get("Person_Position_Name", "董監事"))
        if d.get("Juristic_Person_Name"):
            add("company", d["Juristic_Person_Name"], f"{d.get('Person_Name','')} 所代表法人")
    return targets


def trace(company, directors, full=False, sample=3):
    uno = company["Business_Accounting_NO"]
    home_city = loc_city(company.get("Company_Location"))
    targets = build_targets(company, directors)
    results = []
    for t in targets:
        entry = {**t, "as_donor": None, "as_candidate": None}
        # everyone: appears as a 捐贈者?  search the distinctive core of the name
        donor_total, donor_rows = ardata_query(
            {"donor": core_name(t["name"])}, full=full, sample=sample)
        for r in donor_rows:
            if t["kind"] == "company" and t["note"].startswith("統編"):
                # company donor: donorIdentifier is the 統編 → confirm exactly
                r["_exact_match"] = (str(r.get("donorIdentifier") or "") == str(uno))
            elif t["kind"] == "person":
                # individual donor: first letter of (masked) ID → registration city
                city = id_city(str(r.get("donorIdentifier") or ""))
                r["_id_city"] = city
                r["_city_match"] = bool(city and home_city and city == home_city)
        entry["as_donor"] = {"count": donor_total, "sample": donor_rows}
        # people: are they themselves a 擬參選人/收受者?
        if t["kind"] == "person":
            cand_total, cand_rows = ardata_query(
                {"keyword": t["name"]}, full=full, sample=sample)
            entry["as_candidate"] = {"count": cand_total, "sample": cand_rows}
        results.append(entry)
        time.sleep(0.2)
    return {"company": company, "directors": directors, "targets": results}


# ---------- reporting ----------
def _fmt_donor_row(r):
    amt = r.get("donationAmount") or r.get("receivedAmount") or 0
    ident = r.get("donorIdentifier")
    if r.get("_exact_match"):
        flag = "  ✓統編相符"
    elif r.get("_city_match"):
        flag = f"  ★戶籍同縣市({r.get('_id_city')})"
    elif r.get("_id_city"):
        flag = f"  ⚠戶籍{r.get('_id_city')}"
    else:
        flag = ""
    return (f"      → 收受方「{r.get('name')}」({r.get('electionName') or '—'}) "
            f"{r.get('transactionDate','')[:10]}  ${int(amt):,}  捐贈者「{r.get('donor')}」"
            f"{(' #'+str(ident)) if ident else ''}{flag}")


def report(data):
    c = data["company"]
    print("=" * 72)
    print(f"公司：{c['Company_Name']}  (統編 {c['Business_Accounting_NO']})")
    print(f"代表人：{c.get('Responsible_Name','—')}   狀態：{c.get('Company_Status_Desc','')}")
    ds = data["directors"]
    print(f"董監事（{len(ds)}）：" + "、".join(
        f"{d.get('Person_Position_Name','')} {d.get('Person_Name','')}"
        + (f"（代表 {d['Juristic_Person_Name']}）" if d.get("Juristic_Person_Name") else "")
        for d in ds) or "（無）")
    print("=" * 72)
    print("\n政治獻金交叉比對（監察院 ardata）：\n")
    any_hit = False
    for t in data["targets"]:
        head = f"● [{t['kind']}] {t['name']}" + (f"（{t['note']}）" if t["note"] else "")
        lines = []
        d = t["as_donor"]
        if d and d["count"]:
            any_hit = True
            lines.append(f"   作為捐贈者：{d['count']} 筆")
            lines += [_fmt_donor_row(r) for r in d["sample"]]
        cand = t["as_candidate"]
        if cand and cand["count"]:
            any_hit = True
            lines.append(f"   作為擬參選人/收受者：{cand['count']} 筆")
            for r in cand["sample"]:
                lines.append(f"      → {r.get('name')}（{r.get('electionName') or '—'}）"
                             f" 收入/支出明細 {cand['count']} 筆")
        if lines:
            print(head)
            print("\n".join(lines))
            print()
    if not any_hit:
        print("   （此公司與其關係人在政治獻金資料中查無紀錄）\n")
    print("註：公司捐贈者帶有統編，「✓統編相符」為精確命中。個人捐贈者僅有遮罩身分證號，"
          "同名可能為不同人；以首碼推得戶籍縣市，「★戶籍同縣市」與公司所在地相符（較可能為本人），"
          "「⚠戶籍」為其他縣市（較可能為同名他人），僅供研判線索之用。")


def main():
    ap = argparse.ArgumentParser(description="公司→關係人→政治獻金 追蹤")
    ap.add_argument("name", nargs="?", help="公司名稱（關鍵字）")
    ap.add_argument("--uno", help="直接指定統一編號，略過名稱搜尋")
    ap.add_argument("--pick", help="名稱搜尋多筆時，指定要分析的統編")
    ap.add_argument("--full", action="store_true", help="抓取完整明細（較慢），非僅樣本")
    ap.add_argument("--json", metavar="FILE", help="將完整結果輸出為 JSON")
    args = ap.parse_args()

    if not args.name and not args.uno:
        ap.error("請提供公司名稱，或用 --uno 指定統編")

    if args.uno:
        flt = f"Business_Accounting_NO eq {args.uno}"
        url = f"{GCIS}/{DS_COMPANY_SEARCH}?$format=json&$filter={urllib.parse.quote(flt + ' and Company_Status eq 01')}"
        hits = json.loads(_get(url, _GCIS_CTX) or b"[]")
        if not hits:  # fall back to application-2 dataset which keys on 統編 only
            url2 = f"{GCIS}/5F64D864-61CB-4D0D-8AD9-492047CC1EA6?$format=json&$filter={urllib.parse.quote(flt)}"
            hits = json.loads(_get(url2, _GCIS_CTX) or b"[]")
    else:
        hits = gcis_search(args.name)

    if not hits:
        print(f"查無公司：{args.name or args.uno}"); sys.exit(1)

    if args.pick:
        hits = [h for h in hits if h["Business_Accounting_NO"] == args.pick] or hits
    if len(hits) > 1 and not args.pick:
        print(f"找到 {len(hits)} 家符合「{args.name}」，預設分析第一筆。其餘可用 --pick <統編>：")
        for h in hits[:20]:
            print(f"  {h['Business_Accounting_NO']}  {h['Company_Name']}  代表人:{h.get('Responsible_Name','')}")
        print()
    company = hits[0]
    directors = gcis_directors(company["Business_Accounting_NO"])
    data = trace(company, directors, full=args.full)
    report(data)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"\n[完整結果已寫入 {args.json}]")


if __name__ == "__main__":
    main()
