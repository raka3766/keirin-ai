"""過去の開催を月ごとに取得する（続きから再開できる）。
  usage: python crawl.py 2026-11 2024-01 [--detail]
  保存: data/raw/day/{YYYYMMDD}_{場コード}.json.gz  … 出走表一覧(PJ0305)・結果一覧(PJ0306)・開催情報(PC0201)
        data/raw/card/{YYYYMMDD}_{場コード}_{R}.json.gz … 詳しい出走表(PJ0315)（--detail のときだけ）
"""
import sys, re, datetime as dt
import kj


def months(a, b):
    y, m = map(int, a.split("-"))
    y2, m2 = map(int, b.split("-"))
    while (y, m) >= (y2, m2):
        yield y, m
        m -= 1
        if m == 0:
            y, m = y - 1, 12


def crawl_meet(c, encp, detail, today, have=kj.exists):
    """1開催ぶん。戻り値: 新しく保存した開催日のキーのリスト（day/YYYYMMDD_場コード）
      have(name) が True の日は取り直さない。当日に取得した詳しい出走表（today/...）が残っていれば一緒に保存する。"""
    first = kj.embedded(c.meet(encp, "PJ0305"))
    cd = first.get("PC0201", {}).get("C0201data", {})
    days = [k.get("encParaK") for k in (cd.get("C0201kaisai") or []) if k.get("encParaK")] or [encp]
    got = []
    for i, dk in enumerate(days):
        sl = first if (i == 0 and dk == encp) else kj.embedded(c.meet(dk, "PJ0305"))
        p5 = sl.get("PJ0305")
        if not p5 or not p5.get("kaisaihi"):
            continue
        date, jcd = str(p5["kaisaihi"]), str(p5.get("keirinCd"))
        name = f"day/{date}_{jcd}"
        if date >= today or have(name):
            continue
        info = sl.get("PC0201", {}).get("C0201data", {})
        kl = kj.embedded(c.meet(dk, "PJ0306"))
        res = kl.get("PJ0306")
        if not res or not res.get("resultList"):
            continue       # 中止などで結果がない日
        rec = dict(date=date, jcd=jcd, card=p5, result=res,
                   info={k: info.get(k) for k in ("raceName", "joName", "imgGradeAlt", "imgKkbnAlt", "C0201racedtl")},
                   races=[dict(no=k + 1, tok=r.get("encParaR")) for k, r in enumerate(info.get("C0201race") or [])])
        if detail:
            rec["detail"] = {}
            for r in rec["races"]:
                if r["tok"]:
                    d = kj.embedded(c.race(r["tok"]))
                    rec["detail"][str(r["no"])] = d.get("PJ0315")
        else:
            cached = kj.load("today/" + name[4:])
            if cached and cached.get("detail"):
                rec["detail"] = cached["detail"]
        for r in rec["races"]:
            r.pop("tok", None)
        kj.save(name, rec)
        got.append(name)
    return got


def main(a, b, detail=False):
    c = kj.Client()
    today = dt.date.today().strftime("%Y%m%d")
    for y, m in months(a, b):
        cal = c.calendar(y, m)
        links = kj.meet_links(cal)
        n = 0
        for encp, dkbn in links:
            try:
                n += len(crawl_meet(c, encp, detail, today))
            except Exception as e:
                print("meet failed", y, m, e, flush=True)
        print(f"{y}-{m:02d} meets {len(links)} new days {n} requests {c.n}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], "--detail" in sys.argv)
