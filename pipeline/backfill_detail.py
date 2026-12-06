"""取得済みの開催日（data/raw/day）に、あとから詳しい出走表（PJ0315）を追加する。
  usage: python backfill_detail.py 2026-08 2026-07 [--reverse]
"""
import sys, datetime as dt
import kj
from crawl import months


def fill_meet(c, encp):
    first = kj.embedded(c.meet(encp, "PJ0305"))
    cd = first.get("PC0201", {}).get("C0201data", {})
    days = [k.get("encParaK") for k in (cd.get("C0201kaisai") or []) if k.get("encParaK")] or [encp]
    got = 0
    for i, dk in enumerate(days):
        sl = first if (i == 0 and dk == encp) else kj.embedded(c.meet(dk, "PJ0305"))
        p5 = sl.get("PJ0305")
        if not p5 or not p5.get("kaisaihi"):
            continue
        name = f"day/{p5['kaisaihi']}_{p5.get('keirinCd')}"
        rec = kj.load(name)
        if not rec or (rec.get("detail") and any(rec["detail"].values())):
            continue
        info = sl.get("PC0201", {}).get("C0201data", {})
        detail = {}
        for k, r in enumerate(info.get("C0201race") or []):
            if r.get("encParaR"):
                detail[str(k + 1)] = kj.embedded(c.race(r["encParaR"])).get("PJ0315")
        if detail:
            rec["detail"] = detail
            kj.save(name, rec)
            got += 1
    return got


def main(a, b, reverse=False):
    c = kj.Client()
    for y, m in months(a, b):
        links = kj.meet_links(c.calendar(y, m))
        if reverse:
            links = links[::-1]      # 別プロセスと反対側から進める
        n = 0
        for encp, _ in links:
            try:
                n += fill_meet(c, encp)
            except Exception as e:
                print("meet failed", y, m, e, flush=True)
        print(f"{y}-{m:02d} meets {len(links)} filled {n} requests {c.n}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], "--reverse" in sys.argv)
