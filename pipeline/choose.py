"""予想タイプの設定選び（競輪）。選定期間（テストより前で推定オッズのある期間）の成績だけで決め、テスト期間は確認のみ。"""
import os, pickle, json, itertools
import numpy as np
import strategy as S

SCRATCH = os.environ.get("KEIRIN_SCRATCH", "/tmp")
Z = pickle.load(open(os.path.join(SCRATCH, "kprep.pkl"), "rb"))
B = Z["blocks"]
te = (B == B.max()) & Z["has_odds"]
sel = (B < B.max()) & Z["has_odds"]
pmax, nrun = Z["win"].max(1), Z["mask"].sum(1)
qtr = Z["T"].date.str[:7].values
print("selection", sel.sum(), Z["T"].date[sel].min(), Z["T"].date[sel].max(), "| test", te.sum(), Z["T"].date[te].min(), Z["T"].date[te].max())


def G(base, **grid):
    return [dict(base, **dict(zip(grid, vals))) for vals in itertools.product(*grid.values())]


def ev(m, st):
    idx, P = Z["cand"][st["kind"]]
    O = Z["odds"][st["kind"]]
    hr, hp, hy = Z["hits"][st["kind"]]
    w = m[hr]
    new = np.cumsum(m) - 1
    return S.evaluate(P[m], O[m], st, pmax[m], nrun[m], (new[hr[w]], hp[w], hy[w]))


META = {  # id: (名前, 予想師, ひとこと, 説明, 狙い)
    "gensen": ("厳選", "見送り名人", "条件がそろったレースだけ、本線1点＋押さえ3点の4点で勝負", "AI確率が高く期待値の合う3連単を本線に、押さえを足して4点",
               "当たる確率が高く、しかも配当が見合う3連単があるレースだけを待ち、本線1点に押さえ3点を足した4点で勝負する"),
    "kaishu": ("回収率重視", "ソロバン師匠", "当てるより増やす。期待値の合う買い目がそろったレースだけ", "期待値の高い3連単が複数そろうレースに絞り、長期の回収率を最優先",
               "的中率よりも回収率を優先し、期待値の高い3連単がそろったレースだけを5点で買う"),
    "tekichu": ("的中率重視", "アテル名人", "本命が堅いレースで3連単を広く押さえる", "本命が堅いレースで3連単を確率順に広く買い、的中率を最優先",
                "本命の信頼度が高いレースで、3連単を確率の高い順に15点押さえて的中率を最優先する"),
    "nisha": ("2車単", "カタメ先生", "1・2着の2車を着順どおりに。5点で手堅く", "1着・2着を着順どおりに当てる2車単を5点で",
              "1着と2着を着順どおりに当てる。3連単より当たりやすく、5点に広げて的中率を高める"),
    "balance": ("バランス", "バランス博士", "確率と配当の釣り合いを計算する理論派", "3連単を確率と期待値の両方で絞る標準型",
                "当たる確率が高めで、配当も見合う3連単を本線に、押さえを足して6点で組む標準型"),
    "chuana": ("中穴", "中穴ハンター", "10倍台〜の“ちょうどいい配当”を多めの点数で", "推定10〜50倍の中配当ゾーンで、人気の割に来る確率が高い3連単",
               "10〜50倍の中配当ゾーンで、売れている割に来る確率が高い3連単を探す。1点あたりは当たりにくいので8点に広げる"),
    "oana": ("大穴", "万車券ドリーマー", "めったに当たらないので点数を多く。当たれば万車券", "推定100倍超の万車券を、多めの点数で狙う",
             "100倍超の万車券だけを狙う。1点ずつはほとんど当たらないので、点数を多くして網を広げる"),
}
TYPES = [
    ("gensen", 0.03, G(dict(kind="tierce", n=1, fill=4), pmin=[.06, .08, .1, .12], ev=[.6, .8, 1.0], fev=[.4, .6, .8], fpmin=[.02, .03, .05]), "roi"),
    ("kaishu", 0.05, G(dict(kind="tierce", by="ev", n=2, fill=5), pmin=[.02, .03], ev=[.9, 1.0, 1.2], fev=[.7, .8, .9, 1.0], fpmin=[.01, .02]), "roi"),
    ("tekichu", 0.12, [dict(kind="tierce", n=15, ev=e, min_pts=15, pmax=(lo, 1.01)) for e in (.3, .4, .5) for lo in (.4, .5, .6)], "hit"),
    ("nisha", 0.15, G(dict(kind="umatan", n=1, fill=5), pmin=[.1, .15], ev=[.6, .7, .8], fev=[.4, .5, .6], fpmin=[.03, .05, .1]), "hit78"),
    ("balance", 0.15, G(dict(kind="tierce", n=3, fill=6), pmin=[.03, .05], ev=[.8, .9], fev=[.6, .7, .8], fpmin=[.01, .02, .03]), "roi"),
    ("chuana", 0.08, G(dict(kind="tierce", by="ev", omin=10, omax=50, n=2, fill=8), ev=[.9, 1.0, 1.2], pmin=[0, .01], fev=[.7, .8, .9]), "roi"),
    ("oana", 0.05, G(dict(kind="tierce", by="ev", omin=100, n=3), ev=[1.0, 1.2, 1.5], pmin=[.002, .004, .006], fill=[8], fev=[.8, 1.0], fpmin=[.002]), "roi"),
]
out = []
for sid, share, cands, goal in TYPES:
    best, widest = None, None
    ysel = qtr[sel]
    for c in cands:
        r, cost, ret = ev(sel, c)
        if widest is None or r["races"] > widest[1]["races"]:
            widest = (c, r)
        if r["races"] / max(sel.sum(), 1) < share:
            continue
        yr = [ret[ysel == y].sum() / max(cost[ysel == y].sum(), 1) for y in sorted(set(ysel))]
        if goal in ("hit", "hit78"):
            if r["roi"] < (0.78 if goal == "hit78" else 0.75):     # 回収率の下限を守る中で的中率を最大に
                continue
            r["score"] = r["hit_rate"]
        else:
            r["score"] = r["roi"] - 0.5 * float(np.std(yr))
        if best is None or r["score"] > best[1]["score"]:
            best = (c, r)
    if best is None:
        # 条件を満たす設定がないときは、いちばん多くのレースで買える設定にする
        print(sid, "no candidate -> widest")
        best = widest
    c, r = best
    t = ev(te, c)[0]
    print(f"{sid:8s} SEL R={r['races']:6d}({r['races'] / sel.sum():.2f}) pts={r['bets'] / r['races']:.1f} hit={r['hit_rate']:.3f} roi={r['roi']:.3f}"
          f" | TEST R={t['races']:5d} hit={t['hit_rate']:.3f} avg={t['avg_pay']:.0f} roi={t['roi']:.3f}  # " + " ".join(f"{k}={x}" for k, x in c.items()), flush=True)
    m = META[sid]
    out.append(dict(c, id=sid, name=m[0], who=m[1], tagline=m[2], desc=m[3], aim=m[4]))
json.dump(out, open(os.path.join(SCRATCH, "kstrategies.json"), "w"), ensure_ascii=False, indent=1)
