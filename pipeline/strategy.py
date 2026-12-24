"""買い目の候補づくり・配当推定・予想タイプの検証（競輪）。

各券種について、レースごとに確率の高い順に K 通りを「候補」として持つ（3連単は120通り、2車単は40通り）。
買い目はこの候補の中から、確率・オッズ（実オッズまたは推定）・期待値の条件で選ぶ。
"""
import numpy as np
import lightgbm as lgb
import model as M
import features

KS = dict(umatan=40, tierce=120)
LABEL = dict(umatan="2車単", tierce="3連単")
SEP = dict(umatan="-", tierce="-")
ORDERED = {"umatan", "tierce"}


def candidates(scores, mask, temps, kinds=tuple(KS), chunk=3000):
    """戻り値 {kind: (idx (R,K) 組index, P (R,K) 確率)}。確率の高い順。"""
    out = {k: ([], []) for k in kinds}
    aux = {"win": [], "top3": []}
    for a in range(0, len(scores), chunk):
        pr = M.all_probs(scores[a:a + chunk], mask[a:a + chunk], temps)
        aux["win"].append(pr["win"]); aux["top3"].append(pr["top3"])
        for k in kinds:
            P = pr[k]
            K = min(KS[k], P.shape[1])
            idx = np.argpartition(-P, K - 1, axis=1)[:, :K]
            p = np.take_along_axis(P, idx, 1)
            o = np.argsort(-p, axis=1)
            out[k][0].append(np.take_along_axis(idx, o, 1)); out[k][1].append(np.take_along_axis(p, o, 1).astype(np.float32))
    res = {k: (np.concatenate(v[0]), np.concatenate(v[1])) for k, v in out.items()}
    return res, np.concatenate(aux["win"]), np.concatenate(aux["top3"])


def combo_horses(kind, idx):
    """候補の組index → 馬の枠index (R,K,頭数)"""
    return M.COMBOS[kind][idx]


# ---------------- 配当推定 ----------------
# 配当推定に使う「買う人が見る情報」（競走得点の順位、車番、同じライン など）
RID_COLS = ["score_z", "score_rk", "h_rate_z", "car", "kyu_n", "style_n", "ln_pos", "h_t3f", "reg_id"]
REG_ID = {r: i for i, r in enumerate(["北日本", "関東", "南関東", "中部", "近畿", "中国", "四国", "九州"])}


def rider_arrays(D):
    """D（1行=1選手、race_table と同じ並び）→ (R, MAXN, len(RID_COLS))"""
    D = D.assign(reg_id=D["region"].map(REG_ID).fillna(-1).astype(float))
    return features.to_padded(D, RID_COLS)[0]


def payout_features(kind, idx, P, win, race, mkt=None, place_odds=None, rid=None):
    """(R,K) の候補 → (R*K, F)。race: dict(n, cls, surf, dist)。mkt: (R,MAXN) 市場の確率。rid: rider_arrays の出力"""
    R, K = idx.shape
    h = combo_horses(kind, idx)                                   # (R,K,a)
    rows = np.arange(R)[:, None, None]
    pw = win[rows, h]                                             # 各馬の単勝確率
    if kind not in ORDERED:
        pw_s = -np.sort(-pw, axis=2)
    else:
        pw_s = pw
    ent = -(win * np.log(win + 1e-12)).sum(1)
    f = [P, np.log(P + 1e-9), np.tile(np.arange(K, dtype=np.float32), (R, 1)), np.repeat(race["n"][:, None], K, 1),
         np.repeat(win.max(1)[:, None], K, 1), np.repeat(ent[:, None], K, 1),
         np.repeat(race["cls"][:, None], K, 1), np.repeat(race["surf"][:, None], K, 1), np.repeat(race["dist"][:, None], K, 1)]
    f += [pw_s[:, :, j] for j in range(h.shape[2])]
    if mkt is not None:
        pm = mkt[rows, h]
        pm_s = -np.sort(-pm, axis=2) if kind not in ORDERED else pm
        f += [pm_s[:, :, j] for j in range(h.shape[2])]
        f.append(np.log(np.maximum(pm, 1e-6)).sum(2))
    if rid is not None:
        a = h.shape[2]
        g = lambda c: rid[rows, h, RID_COLS.index(c)]
        for c in RID_COLS[:-1]:
            v = g(c)
            f += [v[:, :, j] for j in range(a)]
        reg = g("reg_id")
        same = lambda i, j: ((reg[:, :, i] == reg[:, :, j]) & (reg[:, :, i] >= 0)).astype(np.float32)
        f.append(same(0, 1))
        if a == 3:
            f += [same(1, 2), same(0, 2)]
        f.append(np.nan_to_num(g("score_rk"), nan=5).sum(2))
    if place_odds is not None and kind == "place":
        f += [place_odds[0][rows[:, :, 0], h[:, :, 0]], place_odds[1][rows[:, :, 0], h[:, :, 0]]]
    return np.stack(f, axis=2).reshape(R * K, -1).astype(np.float32)


PAY_PARAMS = dict(objective="gamma", learning_rate=0.05, num_leaves=31, min_data_in_leaf=50, feature_fraction=0.9,
                  bagging_fraction=0.8, bagging_freq=1, lambda_l2=5.0, verbose=-1, num_threads=4, seed=3)


def hit_positions(idx, hits):
    """hits: [レースごとの [(組index, 円)]] → 候補内の位置 (rows, pos, yen)。候補外の的中は除く。"""
    rows, pos, yen = [], [], []
    for i, lst in enumerate(hits):
        for j, y in lst:
            w = np.flatnonzero(idx[i] == j)
            if len(w):
                rows.append(i); pos.append(int(w[0])); yen.append(y)
    return np.array(rows, dtype=int), np.array(pos, dtype=int), np.array(yen, dtype=float)


def train_payout(kind, X_hit, yen, rounds=300):
    return lgb.train(PAY_PARAMS, lgb.Dataset(X_hit, yen / 100.0), num_boost_round=rounds)


# ---------------- 確率の補正 ----------------
# 着順モデルの確率だけで期待値を計算すると、推定オッズと食い違う組（＝AIが過大評価した組）ばかり選んでしまう。
# 推定オッズは「過去にいくらで的中したか」から来る別の見立てなので、両方を合わせて確率を出し直す。
def blend(P, O, ab):
    """候補 (R,K) の確率 P と推定オッズ O → 補正後の確率。log Q = a·log P − b·log O（候補内の合計は P と同じ）"""
    a, b = ab
    x = np.where(P > 0, a * np.log(np.maximum(P, 1e-9)) - b * np.log(np.maximum(O, 1.0)), -np.inf)
    e = np.exp(x - x.max(1, keepdims=True))
    return (e / e.sum(1, keepdims=True) * P.sum(1, keepdims=True)).astype(np.float32)


def fit_blend(P, O, rows, pos, start=(0.1, 1.05)):
    """的中した組の対数尤度が最大になる (a, b)。rows/pos は hit_positions の出力"""
    from scipy.optimize import minimize
    P, O = P[rows], O[rows]
    r, tot = np.arange(len(rows)), P.sum(1)
    f = lambda t: -np.log(np.maximum(blend(P, O, t)[r, pos] / tot, 1e-12)).mean()
    return [float(x) for x in minimize(f, start, method="Nelder-Mead", options=dict(xatol=2e-3, fatol=1e-6)).x]


# ---------------- 買い目の選択 ----------------
def tickets(P, O, st, pmax, n_run):
    """候補 (R,K) から戦略 st の買い目マスクを返す。P: 確率, O: オッズ（実 or 推定）"""
    elig = P > 0
    if st.get("pmin"):
        elig &= P >= st["pmin"]
    EV = P * O
    if "ev" in st:
        elig &= EV >= st["ev"]
    if "omin" in st:
        elig &= O >= st["omin"]
    if "omax" in st:
        elig &= O < st["omax"]
    key = np.where(elig, EV if st.get("by") == "ev" else P, -1.0)
    order = np.argsort(-key, axis=1)[:, :st["n"]]
    mask = np.zeros(P.shape, dtype=bool)
    np.put_along_axis(mask, order, True, axis=1)
    mask &= elig
    if st.get("fill"):
        loose = P > 0
        if st.get("fpmin"):
            loose &= P >= st["fpmin"]
        if "omin" in st:
            loose &= O >= st["omin"]
        if "omax" in st:
            loose &= O < st["omax"]
        if st.get("fev"):
            loose &= EV >= st["fev"]
        k2 = np.where(loose | mask, EV if st.get("by") == "ev" else P, -1.0) + 1e6 * mask
        sel = np.argsort(-k2, axis=1)[:, :st["fill"]]
        m2 = np.zeros(P.shape, dtype=bool)
        np.put_along_axis(m2, sel, True, axis=1)
        m2 &= (loose | mask)
        mask = m2 & (mask.any(1) & (m2.sum(1) >= st["fill"]))[:, None]
    if st.get("min_pts"):
        mask &= (mask.sum(1) >= st["min_pts"])[:, None]
    lo, hi = st.get("pmax", (0, 1.01))
    ok = (pmax >= lo) & (pmax < hi)
    lo, hi = st.get("field", (0, 99))
    ok &= (n_run >= lo) & (n_run <= hi)
    return mask & ok[:, None]


def evaluate(P, O, st, pmax, n_run, hit):
    """hit: hit_positions の戻り値 (rows, pos, yen)。戻り値: 集計 dict, レース別 cost, ret"""
    mask = tickets(P, O, st, pmax, n_run)
    cost = mask.sum(1) * 100.0
    ret = np.zeros(len(P))
    rows, pos, yen = hit
    if len(rows):
        w = mask[rows, pos]
        np.add.at(ret, rows[w], yen[w])
    played = cost > 0
    out = dict(races=int(played.sum()), bets=int(mask.sum()), cost=float(cost.sum()), ret=float(ret.sum()), hits=int((ret > 0).sum()),
               roi=float(ret.sum() / max(cost.sum(), 1)), hit_rate=float((ret > 0).sum() / max(played.sum(), 1)),
               avg_pay=float(ret.sum() / max((ret > 0).sum(), 1)))
    return out, cost, ret
