"""学習・検証用のレース単位の表（1〜3着、払戻、車番の並び）を作る。"""
import numpy as np
import pandas as pd
import model as M
from parse import load
from features import to_padded

KIND_LIST = ["umatan", "tierce"]
PAYKIND = {"ex": "umatan", "tri": "tierce"}
_IDX = {k: {tuple(c): i for i, c in enumerate(M.COMBOS[k].tolist())} for k in ("umaren", "wide", "umatan", "trio", "tierce")}


def race_table(D):
    """D（features.build の出力）→ dict(T=レース表, mask, place, num, top3, ridx, slot, valid)"""
    cols = ["place", "car"]
    X, mask, ridx, slot = to_padded(D, cols)
    place = np.nan_to_num(X[:, :, 0], nan=0).astype(int)
    num = np.nan_to_num(X[:, :, 1], nan=0).astype(int)
    T = D.groupby("race_id", sort=False).agg(date=("date", "first"), venue=("venue", "first"), jcd=("jcd", "first"), rno=("rno", "first"),
                                             n=("car", "size"), cls=("cls_n", "first"), stage=("stage", "first"),
                                             has=("has_result", "all")).reset_index()
    top3 = M.top3_index(place, mask)
    T["valid"] = T["has"].values & (top3.min(1) >= 0) & (T["n"].values >= 5) & (T["n"].values <= M.MAXN)
    return dict(T=T, mask=mask, place=place, num=num, top3=top3, ridx=ridx, slot=slot)


def payout_index(T, num, kinds=KIND_LIST):
    """払戻表 → {kind: [レースごとの [(組index, 払戻円), ...]]}。組index は model.COMBOS の並び（枠=車番順の位置。欠車があると車番と位置はずれる）。"""
    P = load("pays")
    P = P.assign(kind=P.kind.map(PAYKIND))
    P = P[P.race_id.isin(set(T.race_id)) & P.kind.isin(kinds)]
    pos = {r: i for i, r in enumerate(T.race_id.values)}
    slot_of = [{int(n): s for s, n in enumerate(row) if n > 0} for row in num]
    out = {k: [[] for _ in range(len(T))] for k in kinds}
    for rid, kind, combo, yen in zip(P.race_id.values, P.kind.values, P.combo.values, P.yen.values):
        i = pos[rid]
        try:
            s = [slot_of[i][int(x)] for x in str(combo).split("-")]
        except (KeyError, ValueError):
            continue     # 欠車など、表にいない車番
        j = _IDX[kind].get(tuple(s))
        if j is not None:
            out[kind][i].append((j, int(yen)))
    return out


def hit_matrix(pay, kind, n_combos):
    """[(組, 円)] のリスト → 疎な (rows, cols, yen) 配列"""
    rows, cols, yen = [], [], []
    for i, lst in enumerate(pay[kind]):
        for j, y in lst:
            rows.append(i); cols.append(j); yen.append(y)
    return np.array(rows, dtype=int), np.array(cols, dtype=int), np.array(yen, dtype=float)
