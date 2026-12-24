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
    P = Z["q"][st["kind"]]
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
# (id, 購入率の下限と上限, 設定の候補, ねらい)。ねらいが数値のときは「回収率がその値以上」の中で的中率を最大にする。
# 期待値は補正後の確率（S.blend）で計算する。控除率25%なので平均は0.75前後、1.0を超える買い目はほとんどない。
TYPES = [
    ("gensen", (.03, .12), G(dict(kind="tierce", n=1, fill=4), pmin=[.08, .1, .12, .15], ev=[.7, .75, .8, .85], fev=[.5, .6, .7], fpmin=[.02, .03]), "roi"),
    ("kaishu", (.05, .2), G(dict(kind="tierce", by="ev", n=2, fill=5), pmin=[.01, .02, .03], ev=[.8, .85, .9], fev=[.7, .75, .8, .85], fpmin=[.005, .01, .02]), "roi"),
    ("tekichu", (.12, .5), [dict(kind="tierce", n=15, ev=e, min_pts=15, pmax=(lo, 1.01)) for e in (.3, .45, .5, .55) for lo in (.4, .45, .5, .55, .6)], .74),
    ("nisha", (.15, .5), G(dict(kind="umatan", n=1, fill=5), pmin=[.15, .2, .25], ev=[.6, .7, .75, .8], fev=[.4, .5, .6, .65], fpmin=[.03, .05]), .76),
    ("balance", (.15, .4), G(dict(kind="tierce", n=3, fill=6), pmin=[.02, .03, .05], ev=[.7, .75, .8], fev=[.6, .65, .7, .75], fpmin=[.01, .02]), "roi"),
    ("chuana", (.08, .25), G(dict(kind="tierce", by="ev", omin=10, omax=50, n=2, fill=8), ev=[.8, .85, .9], pmin=[0, .01], fev=[.65, .7, .75, .8]), "roi"),
    ("oana", (.05, .2), G(dict(kind="tierce", by="ev", omin=100, n=3, fill=8), ev=[.65, .7, .75, .8], pmin=[.002, .004], fev=[.55, .6, .65, .7], fpmin=[.001, .002]), "roi"),
]
out = []
for sid, share, cands, goal in TYPES:
    best, widest = None, None
    ysel = qtr[sel]
    for c in cands:
        r, cost, ret = ev(sel, c)
        if widest is None or r["races"] > widest[1]["races"]:
            widest = (c, r)
        if not share[0] <= r["races"] / max(sel.sum(), 1) <= share[1]:
            continue
        yr = [ret[ysel == y].sum() / max(cost[ysel == y].sum(), 1) for y in sorted(set(ysel))]
        if goal != "roi":
            if r["roi"] < goal:                                    # 回収率の下限を守る中で的中率を最大に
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
