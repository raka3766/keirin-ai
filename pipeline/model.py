"""着順モデル（競輪）。

LightGBM を Plackett-Luce（1〜3着の並び）尤度のカスタム目的関数で学習し、各馬の「強さスコア」を出す。
出走は5〜9車とレースごとに違うので、(レース, 9枠) に詰めてマスクで扱う。
スコアから、単勝・2車単・3連単などの確率を計算する。
"""
import itertools
import numpy as np
import lightgbm as lgb
from scipy.optimize import minimize

MAXN = 9
STAGE_W = (1.0, 0.7, 0.5)
NEG = -1e9


def top3_index(place, mask):
    """(R,18) の着順 → (R,3) 1〜3着の枠index。同着は馬番の若い順。3頭に満たなければ -1。"""
    key = np.where(mask & (place > 0), place + np.arange(MAXN) * 1e-3, 1e9)
    order = np.argsort(key, axis=1)[:, :3]
    ok = np.take_along_axis(key, order, 1) < 1e8
    return np.where(ok.all(1, keepdims=True), order, -1)


def _stage_probs(s, rem):
    z = np.where(rem, s, NEG)
    z = z - z.max(1, keepdims=True)
    p = np.exp(z) * rem
    return p / p.sum(1, keepdims=True)


def make_objective(top3, mask, ridx, slot):
    R = len(top3)
    rows = np.arange(R)

    def obj(preds, _data):
        s = np.zeros((R, MAXN)); s[ridx, slot] = preds
        grad = np.zeros_like(s); hess = np.zeros_like(s)
        rem = mask.copy()
        for k in range(3):
            p = _stage_probs(s, rem)
            grad += STAGE_W[k] * p
            grad[rows, top3[:, k]] -= STAGE_W[k]
            hess += STAGE_W[k] * p * (1 - p)
            rem[rows, top3[:, k]] = False
        return grad[ridx, slot], np.maximum(hess[ridx, slot], 1e-6)

    return obj


def pl_loss(s, top3, mask, t=(1, 1, 1)):
    rows = np.arange(len(top3)); rem = mask.copy(); out = []
    for k in range(3):
        p = _stage_probs(s * t[k], rem)
        out.append(-np.log(np.maximum(p[rows, top3[:, k]], 1e-12)).mean())
        rem[rows, top3[:, k]] = False
    return out


def make_eval(top3, mask, ridx, slot):
    def ev(preds, _data):
        s = np.zeros(mask.shape); s[ridx, slot] = preds
        return "pl", float(sum(pl_loss(s, top3, mask))), False
    return ev


PARAMS = dict(learning_rate=0.03, num_leaves=31, min_data_in_leaf=100, feature_fraction=0.6, bagging_fraction=0.8,
              bagging_freq=1, lambda_l2=10.0, verbose=-1, num_threads=4, seed=7)


def train(X, top3, mask, ridx, slot, valid=None, rounds=1500, feats=None, params=None):
    """X: 行×特徴量（レース順）。top3/mask はレース単位、ridx/slot は各行のレース番号と枠。"""
    p = dict(PARAMS, **(params or {}))
    p["objective"] = make_objective(top3, mask, ridx, slot)
    dtr = lgb.Dataset(X, feature_name=feats, free_raw_data=False)
    kw = {}
    if valid is not None:
        Xv, t3v, mv, rv, sv = valid
        kw = dict(valid_sets=[lgb.Dataset(Xv, reference=dtr)], feval=make_eval(t3v, mv, rv, sv),
                  callbacks=[lgb.early_stopping(100, verbose=False), lgb.log_evaluation(200)])
    return lgb.train(p, dtr, num_boost_round=rounds, **kw)


def fit_temps(s, top3, mask):
    """1着・2着・3着それぞれの温度（スコアの効き具合）を最尤推定"""
    out = []
    rows = np.arange(len(top3)); rem = mask.copy()
    for k in range(3):
        r_ = rem.copy()
        f = lambda t: -np.log(np.maximum(_stage_probs(s * t[0], r_)[rows, top3[:, k]], 1e-12)).mean()
        out.append(float(minimize(f, [1.0], method="Nelder-Mead").x[0]))
        rem[rows, top3[:, k]] = False
    return out


# ---------------- 各券種の確率 ----------------
PAIRS = np.array(list(itertools.combinations(range(MAXN), 2)))          # 36 2車複・ワイド
TRIOS = np.array(list(itertools.combinations(range(MAXN), 3)))          # 84 3連複
PERM2 = np.array(list(itertools.permutations(range(MAXN), 2)))          # 72 2車単
PERM3 = np.array(list(itertools.permutations(range(MAXN), 3)))          # 504 3連単
COMBOS = {"win": np.arange(MAXN)[:, None], "place": np.arange(MAXN)[:, None], "umaren": PAIRS, "wide": PAIRS,
          "umatan": PERM2, "trio": TRIOS, "tierce": PERM3}
_TRIO_IDX = {tuple(t): i for i, t in enumerate(TRIOS)}
_P3_TRIO = np.array([_TRIO_IDX[tuple(sorted(p))] for p in PERM3])


def all_probs(s, mask, temps=(1, 1, 1), kinds=("win", "place", "umaren", "wide", "trio", "tierce"), place_k=None):
    """s:(R,18) スコア → 各券種の確率 {kind: (R, 組数)}。place_k: 複勝の対象着順(頭数7以下は2着まで)"""
    R = len(s)
    w = [np.exp(np.where(mask, s * t, NEG) - np.where(mask, s * t, NEG).max(1, keepdims=True)) * mask for t in temps]
    p1 = w[0] / w[0].sum(1, keepdims=True)
    W2, W3 = w[1].sum(1), w[2].sum(1)
    a, b, c = PERM3[:, 0], PERM3[:, 1], PERM3[:, 2]
    e = p1[:, a] * w[1][:, b] / np.maximum(W2[:, None] - w[1][:, a], 1e-12)                     # 1-2着
    T = e * w[2][:, c] / np.maximum(W3[:, None] - w[2][:, a] - w[2][:, b], 1e-12)             # (R,4896) 3連単
    out = {"win": p1}
    if "tierce" in kinds:
        out["tierce"] = T
    trio = np.zeros((R, len(TRIOS)))
    np.add.at(trio.T, _P3_TRIO, T.T)
    out["trio"] = trio
    # 2着以内・3着以内
    ex = np.zeros((R, MAXN, MAXN))
    np.add.at(ex.reshape(R, -1).T, a * MAXN + b, T.T)       # P(a 1着, b 2着)（3着を周辺化）
    top2 = ex.sum(2) + ex.sum(1)
    in3 = np.zeros((R, MAXN))
    for col in (a, b, c):
        np.add.at(in3.T, col, T.T)
    out["umaren"] = ex[:, PAIRS[:, 0], PAIRS[:, 1]] + ex[:, PAIRS[:, 1], PAIRS[:, 0]]
    out["umatan"] = ex[:, PERM2[:, 0], PERM2[:, 1]]         # 2車単（1着→2着）
    wide = np.zeros((R, MAXN, MAXN))
    for x, y in ((0, 1), (0, 2), (1, 2)):
        np.add.at(wide.reshape(R, -1).T, np.minimum(TRIOS[:, x], TRIOS[:, y]) * MAXN + np.maximum(TRIOS[:, x], TRIOS[:, y]), trio.T)
    out["wide"] = wide[:, PAIRS[:, 0], PAIRS[:, 1]]
    n = mask.sum(1)
    k = np.where(n >= 8, 3, 2) if place_k is None else place_k
    out["place"] = np.where((k == 3)[:, None], in3, top2)
    out["top3"], out["top2"] = in3, top2
    return out
