"""特徴量（競輪）。各出走について「その日より前」の結果だけから作る。

  選手の成績: 1着・2連対・3連対の率（長期・直近）、対戦相手の強さを加味したレーティング、決まり手の傾向、
              クラス（S/A/チャレンジ/ガールズ）、休養日数、当場成績
  ライン（推定）: 同じ地区の選手の人数・その中での順位・先行役（逃/両）の有無・地区グループの強さ
  詳しい出走表（直近分と当日のみ）: 競走得点、級班、期別、年齢、勝率・連対率、決まり手の回数
"""
import numpy as np
import pandas as pd
from parse import load

MAXN = 9
CLS = {"S": 4, "A": 3, "C": 2, "L": 1, "O": 0}
KYU = {"SS": 7, "S1": 6, "S2": 5, "A1": 4, "A2": 3, "A3": 2, "L1": 1}
STYLE = {"逃": 0, "両": 1, "追": 2}
G_SLOW, G_FAST, G_VEN = 0.985, 0.85, 0.95
K_RATE = 0.12

HIST = ["h_n", "h_win", "h_t2", "h_t3", "h_t3f", "h_rate", "h_rate3", "h_days", "h_cls", "h_nige", "h_makuri", "h_sasi", "h_mark",
        "h_ven_n", "h_ven_t3", "h_last", "h_scls"]


def merged(extra=None):
    """結果ありのレース（＋これから走る出走表 extra=(races, entries)）を1行=1選手の表にする"""
    R, E = load("races"), load("entries")
    if extra is not None:
        er, ee = extra
        er, ee = er[~er.race_id.isin(R.race_id)], ee[~ee.race_id.isin(R.race_id)]
        R, E = pd.concat([R, er], ignore_index=True), pd.concat([E, ee], ignore_index=True)
    D = E.merge(R, on="race_id", how="inner")
    D = D[(D["n"] >= 5) & (D["n"] <= MAXN)]
    D = D.sort_values(["date", "race_id", "car"]).reset_index(drop=True)
    D["cls_n"] = D["cls"].map(CLS).fillna(0).astype(float)
    D["has_result"] = D["has_result"].astype(bool)
    return D


def history_features(D):
    n = len(D)
    out = np.full((n, len(HIST)), np.nan, dtype=np.float32)
    ix = {c: i for i, c in enumerate(HIST)}
    dates = pd.to_datetime(D["date"]).values.astype("datetime64[D]").astype(np.int64)
    racer, jcd, place, cls, kim = D["racer"].values, D["jcd"].values, D["place"].values, D["cls_n"].values, D["kimarite"].fillna("").values
    rid, has = D["race_id"].values, D["has_result"].values
    S = {}       # 選手ごとの状態
    V = {}       # (選手, 場)
    starts = np.concatenate([[0], np.flatnonzero(np.diff(dates)) + 1])
    ends = np.concatenate([starts[1:], [n]])
    shr = lambda a, w, p, k=4.0: (a + k * p) / (w + k)
    for s, e in zip(starts, ends):
        d = dates[s]
        for i in range(s, e):
            o = out[i]
            st = S.get(racer[i])
            if st:
                w = st["w"]
                o[ix["h_n"]] = st["n"]
                o[ix["h_win"]] = shr(st["win"], w, 0.14)
                o[ix["h_t2"]] = shr(st["t2"], w, 0.28)
                o[ix["h_t3"]] = shr(st["t3"], w, 0.42)
                o[ix["h_t3f"]] = shr(st["t3f"], st["wf"], 0.42, 2.0)
                o[ix["h_rate"]], o[ix["h_rate3"]] = st["r"], st["r3"]
                o[ix["h_days"]] = min(d - st["last"], 200)
                o[ix["h_cls"]] = st["cls"] / max(st["cw"], 1e-9)
                for k in ("nige", "makuri", "sasi", "mark"):
                    o[ix["h_" + k]] = st[k] / (w + 4.0)
                o[ix["h_last"]] = st["lastp"]
                o[ix["h_scls"]] = st["scls"]
            else:
                o[ix["h_n"]] = 0
            q = V.get((racer[i], jcd[i]))
            o[ix["h_ven_n"]] = q[0] if q else 0
            if q:
                o[ix["h_ven_t3"]] = shr(q[1], q[0], 0.42, 3.0)
        # ---- この日の結果で更新（レースごと） ----
        i = s
        while i < e:
            j = i
            while j < e and rid[j] == rid[i]:
                j += 1
            if has[i]:
                idx = list(range(i, j))
                for k in idx:
                    if racer[k] not in S:
                        S[racer[k]] = dict(n=0, w=0.0, win=0.0, t2=0.0, t3=0.0, wf=0.0, t3f=0.0, r=0.0, r3=0.0, last=d, cls=0.0, cw=0.0,
                                           nige=0.0, makuri=0.0, sasi=0.0, mark=0.0, lastp=0.0, scls=cls[k])
                # レーティング: 1着のソフトマックス確率に対する実際の結果で更新（相手が強いほど勝ったときの上昇が大きい）
                rs = np.array([S[racer[k]]["r"] for k in idx]); p = np.exp(rs - rs.max()); p /= p.sum()
                r3 = np.array([S[racer[k]]["r3"] for k in idx]); p3 = 1 / (1 + np.exp(-(r3 - r3.mean())))
                p3 = p3 / p3.sum() * min(3, len(idx))
                for m, k in enumerate(idx):
                    st = S[racer[k]]
                    pl = place[k]
                    w1, w2, w3 = float(pl == 1), float(1 <= pl <= 2), float(1 <= pl <= 3)
                    st["n"] += 1
                    st["w"] = st["w"] * G_SLOW + 1
                    st["win"] = st["win"] * G_SLOW + w1; st["t2"] = st["t2"] * G_SLOW + w2; st["t3"] = st["t3"] * G_SLOW + w3
                    st["wf"] = st["wf"] * G_FAST + 1; st["t3f"] = st["t3f"] * G_FAST + w3
                    st["r"] += K_RATE * (w1 - p[m]) * len(idx) / 7
                    st["r3"] += K_RATE * (w3 - p3[m])
                    st["cls"] = st["cls"] * G_SLOW + cls[k] * 1.0; st["cw"] = st["cw"] * G_SLOW + 1
                    km = kim[k]
                    for key, mark in (("nige", "逃"), ("makuri", "捲"), ("sasi", "差"), ("mark", "マ")):
                        st[key] = st[key] * G_SLOW + float(pl in (1, 2) and km.startswith(mark))
                    st["last"] = d
                    st["lastp"] = pl if pl else 4
                    st["scls"] = cls[k]
                    q = V.setdefault((racer[k], jcd[k]), [0.0, 0.0])
                    q[0] = q[0] * G_VEN + 1; q[1] = q[1] * G_VEN + w3
            i = j
    return out


REL = ["h_rate", "h_rate3", "h_win", "h_t3", "h_t3f", "h_cls", "score", "win_r", "t3_r", "kyu_n", "h_nige", "h_sasi"]


def line_features(D):
    """同じ地区＝同じライン、という近似でラインの特徴を作る"""
    g = D.groupby(["race_id", "region"], sort=False)
    D["ln_size"] = g["car"].transform("size").astype(float)
    D["is_lead_style"] = D["style"].isin(["逃", "両"]).astype(float)
    D["ln_leads"] = g["is_lead_style"].transform("sum")
    strength = D["h_rate"].fillna(0)
    D["ln_strength"] = strength.groupby([D["race_id"], D["region"]], sort=False).transform("sum")
    D["ln_rank"] = strength.groupby([D["race_id"], D["region"]], sort=False).rank(ascending=False, method="first")
    # 先行役（逃・両で地区内で一番強い）とその番手
    key = D["is_lead_style"] * 10 + strength
    D["ln_pos"] = key.groupby([D["race_id"], D["region"]], sort=False).rank(ascending=False, method="first")
    r = D.groupby("race_id", sort=False)
    D["n_groups"] = r["region"].transform("nunique").astype(float)
    D["n_lead_race"] = r["is_lead_style"].transform("sum")
    D["ln_strength_rk"] = D.groupby("race_id", sort=False)["ln_strength"].rank(ascending=False, method="dense")
    D["ln_has_lead"] = (D["ln_leads"] > 0).astype(float)
    # ラインの競走得点（合計・最大）と、レース内での順位。自分がラインの一番手か。レースの最上位との差
    D["ln_score"] = g["score"].transform("sum")
    D["ln_score_max"] = g["score"].transform("max")
    D["ln_rate_max"] = g["h_rate"].transform("max")
    r = D.groupby("race_id", sort=False)
    D["ln_score_rk"] = r["ln_score"].rank(ascending=False, method="dense")
    D["is_ln_top"] = (D["h_rate"] >= D["ln_rate_max"] - 1e-9).astype(float)
    D["score_gap"] = D["score"] - r["score"].transform("max")
    D["rate_gap"] = D["h_rate"] - r["h_rate"].transform("max")
    return ["ln_size", "is_lead_style", "ln_leads", "ln_strength", "ln_rank", "ln_pos", "n_groups", "n_lead_race", "ln_strength_rk", "ln_has_lead",
            "ln_score", "ln_score_max", "ln_rate_max", "ln_score_rk", "is_ln_top", "score_gap", "rate_gap"]


def build(extra=None):
    D = merged(extra)
    H = history_features(D)
    D = pd.concat([D, pd.DataFrame(H, columns=HIST, index=D.index)], axis=1)
    D["style_n"] = D["style"].map(STYLE).astype(float)
    D["kyu_n"] = D["kyuhan"].map(KYU).astype(float)
    D["pkyu_n"] = D["prev_kyuhan"].map(KYU).astype(float)
    D["hour"] = D["start"].astype(str).str.extract(r"^(\d+)")[0].astype(float)
    D["grade_n"] = D["grade"].map({"GP": 6, "G1": 5, "G2": 4, "G3": 3, "F1": 2, "F2": 1}).fillna(0).astype(float)
    D["debut"] = (D["h_n"] == 0).astype(float)
    feats = ["car", "n", "jcd", "cls_n", "stage", "grade_n", "hour", "style_n", "kyu_n", "pkyu_n", "age", "period", "score",
             "win_r", "t2_r", "t3_r", "nige", "makuri", "sasi", "mark", "back", "home", "stt", "debut"] + HIST
    feats += line_features(D)
    g = D.groupby("race_id", sort=False)
    new = {}
    for c in REL:
        mu, sd = g[c].transform("mean"), g[c].transform("std")
        new[c + "_z"] = (D[c] - mu) / sd.replace(0, np.nan)
        new[c + "_rk"] = g[c].rank(ascending=False, method="average")
        feats += [c + "_z", c + "_rk"]
    D = pd.concat([D, pd.DataFrame(new, index=D.index)], axis=1)
    return D, feats


def to_padded(D, cols):
    rid = D["race_id"].values
    ridx = np.concatenate([[0], np.cumsum(rid[1:] != rid[:-1])])
    slot = D.groupby("race_id", sort=False).cumcount().values
    R = ridx[-1] + 1
    X = np.full((R, MAXN, len(cols)), np.nan, dtype=np.float32)
    X[ridx, slot] = D[cols].values.astype(np.float32)
    mask = np.zeros((R, MAXN), dtype=bool)
    mask[ridx, slot] = True
    return X, mask, ridx, slot


if __name__ == "__main__":
    import time
    t = time.time()
    D, feats = build()
    print(D.shape, len(feats), round(time.time() - t), "s")
    print(D[feats].describe().T[["count", "mean", "min", "max"]].round(3).to_string())
