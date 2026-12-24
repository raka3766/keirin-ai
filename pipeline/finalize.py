"""検証結果を stats.json に書き出し、本番モデル一式を models/ に保存し、直近の開催日の予想JSON（結果つき）を作る。
  前提: train.py → prep.py → choose.py
  usage: KEIRIN_SCRATCH=... python finalize.py [--no-train]   （--no-train: 着順モデルは今の models/model.txt のまま）
"""
import os, sys, json, pickle, glob, gzip
import numpy as np
import lightgbm as lgb
import features, dataset, parse, kj, model as M, strategy as S, publish as PB
from daily import predict_day, results_from

SCRATCH = os.environ.get("KEIRIN_SCRATCH", "/tmp")
BACKFILL_DAYS = 10
NO_TRAIN = "--no-train" in sys.argv

W = pickle.load(open(os.path.join(SCRATCH, "kwf.pkl"), "rb"))
Z = pickle.load(open(os.path.join(SCRATCH, "kprep.pkl"), "rb"))
strategies = json.load(open(os.path.join(SCRATCH, "kstrategies.json")))
for s in strategies:
    s["label"] = S.LABEL[s["kind"]]
    s["min"] = int(s.get("fill") or s.get("min_pts") or 1)
T, B = Z["T"], Z["blocks"]
te = (B == B.max()) & Z["has_odds"]
sel = (B < B.max()) & Z["has_odds"]
pmax, nrun = Z["win"].max(1), Z["mask"].sum(1)


def evaluate_set(m):
    out = {}
    new = np.cumsum(m) - 1
    for st in strategies:
        P = Z["q"][st["kind"]]
        hr, hp, hy = Z["hits"][st["kind"]]
        w = m[hr]
        out[st["id"]] = S.evaluate(P[m], Z["odds"][st["kind"]][m], st, pmax[m], nrun[m], (new[hr[w]], hp[w], hy[w]))
    return out


E = evaluate_set(te)
Tt = T[te].reset_index(drop=True)
dates = sorted(set(Tt.date))
di = np.searchsorted(dates, Tt.date.values)
bc = lambda x: np.bincount(di, x, len(dates)).astype(int).tolist()
rows = {sid: r for sid, (r, _, _) in E.items()}
daily = {sid: dict(races=bc(c > 0), bets=bc(c / 100), hits=bc(g > 0), ret=bc(g)) for sid, (_, c, g) in E.items()}
long_rows = {sid: r for sid, (r, _, _) in evaluate_set(sel).items()}
for sid in rows:
    print(f"{sid:8s} LONG R={long_rows[sid]['races']:6d} hit {long_rows[sid]['hit_rate']:.3f} roi {long_rows[sid]['roi']:.3f} | TEST R={rows[sid]['races']:5d} hit {rows[sid]['hit_rate']:.3f} roi {rows[sid]['roi']:.3f}")
# 基礎精度（テスト期間）
top3 = {rid: t for rid, t in zip(W["T"].race_id.values, W["top3"])}
t3 = np.array([top3[r] for r in Tt.race_id.values])
win = Z["win"][te]
fav = win.argmax(1)
car1 = np.array([Z["num"][te][i, t3[i, 0]] for i in range(len(t3))])
conf = []
pm = win.max(1)
for (rank, lo), hi in zip(PB.CONF, [1.01] + [th for _, th in PB.CONF]):
    m = (pm >= lo) & (pm < hi)
    conf.append(dict(rank=rank, share=float(m.mean()), pred=float(pm[m].mean()) if m.any() else 0, actual=float((fav[m] == t3[m, 0]).mean()) if m.any() else 0))
tri = np.argsort(-Z["q"]["tierce"][te], 1)
hit10 = np.mean([any(tuple(M.COMBOS["tierce"][Z["cand"]["tierce"][0][te][i, j]]) == tuple(t3[i]) for j in tri[i, :10]) for i in range(len(t3))])
v = W["valid"]
d_all = W["T"].date.values
model_stats = dict(win_acc=float((fav == t3[:, 0]).mean()), fav_top3=float((t3 == fav[:, None]).any(1).mean()),
                   car1_rate=float((car1 == 1).mean()), tri_top10=float(hit10), uniform=float(np.mean(1.0 / nrun[te])), conf=conf,
                   train_from=str(d_all[v].min()), train_to=str(d_all[v].max()), train_races=int(v.sum()))
print(model_stats)
old_cfg = json.load(open(os.path.join(PB.MODELS, "config.json"))) if os.path.exists(os.path.join(PB.MODELS, "config.json")) else {}
launch = old_cfg.get("launch_date", PB.now_jst().strftime("%Y-%m-%d"))
keys = ("id", "name", "label", "desc", "kind", "who", "tagline", "aim", "min")
stats = dict(updated=str(d_all[v].max()), strategies=[{k: s.get(k, "") for k in keys} for s in strategies], model=model_stats, launch_date=launch,
             backtest={"from": dates[0], "to": dates[-1], "n_races": int(te.sum()), "rows": rows,
                       "long": {"from": str(T.date[sel].min()), "to": str(T.date[sel].max()), "n_races": int(sel.sum()), "rows": long_rows}},
             daily=dict(dates=dates, rows=daily))

# ---- 本番モデル（全データ）----
os.makedirs(PB.MODELS, exist_ok=True)
D, feats = pickle.load(open(os.path.join(SCRATCH, "kD.pkl"), "rb"))
assert feats == W["feats"]
RT = dataset.race_table(D)
vr = RT["T"].valid.values
rows_ = vr[RT["ridx"]]
new = np.cumsum(vr) - 1
if not NO_TRAIN:
    M.train(D[feats].values.astype(np.float32)[rows_], RT["top3"][vr], RT["mask"][vr], new[RT["ridx"][rows_]], RT["slot"][rows_],
            feats=feats, rounds=W["rounds"], params=W.get("params", dict(learning_rate=0.05, min_data_in_leaf=50))).save_model(os.path.join(PB.MODELS, "model.txt"))
race = dict(n=Z["mask"].sum(1).astype(np.float32), cls=T["cls"].values.astype(np.float32), surf=T["stage"].values.astype(np.float32),
            dist=T["jcd"].values.astype(np.float32))
for k in S.KS:
    idx, P = Z["cand"][k]
    hr, hp, hy = Z["hits"][k]
    X = S.payout_features(k, idx, P, Z["win"], race, rid=Z["rid"])
    S.train_payout(k, X[hr * idx.shape[1] + hp], hy).save_model(os.path.join(PB.MODELS, f"payout_{k}.txt"))
cfg = dict(feats=feats, temps=W["temps"], strategies=strategies, rounds=int(W["rounds"]), launch_date=launch,
           model_tag="v" + str(d_all[v].max()).replace("-", ""), train_races=int(v.sum()), pv=int(old_cfg.get("pv", 0)) + 1, blend=Z["blend"])
if NO_TRAIN:
    cfg.update({k: old_cfg[k] for k in ("model_tag", "train_races", "params") if k in old_cfg})
    t = cfg["model_tag"][1:]
    stats["updated"] = f"{t[:4]}-{t[4:6]}-{t[6:]}"
    stats["model"].update(train_to=stats["updated"], train_races=cfg["train_races"])
json.dump(cfg, open(os.path.join(PB.MODELS, "config.json"), "w"), ensure_ascii=False)

# ---- 直近の開催日: ブラインドモデルで予想を再現し、結果で採点 ----
for f in glob.glob(os.path.join(PB.OUT, "pred", "*.json")):
    if os.path.basename(f)[:10] < launch:
        os.remove(f)
blind = lgb.Booster(model_file=os.path.join(SCRATCH, "kmodel_blind.txt"))
bpay = {k: lgb.Booster(model_file=os.path.join(SCRATCH, f"kpay_blind_{k}.txt")) for k in S.KS}
kinds = {st["id"]: st["kind"] for st in strategies}
bcfg = dict(temps=W["temps"], strategies=strategies)
for date in [x for x in dates if x < launch][-BACKFILL_DAYS:]:
    Dd = D[(D.date == date) & D.race_id.isin(set(Tt.race_id))]
    races = predict_day(Dd, feats, blind, bpay, bcfg, date)
    vname = {}
    for f in glob.glob(os.path.join(kj.RAW, "day", f"{date.replace('-', '')}_*.json.gz")):
        rec = json.load(gzip.open(f, "rt", encoding="utf-8"))
        vname[f"{int(rec['jcd']):02d}"] = parse.norm(rec["info"].get("joName")).replace("競輪場", "")
        for rid, (pays, order, scr, places) in results_from(rec).items():
            if rid in races:
                PB.apply_result(races[rid], kinds, pays, order, scr)
                for h in races[rid]["horses"]:
                    h["place"] = places.get(h["num"], 0)
    venues = {}
    for rid in sorted(races):
        code = rid[8:10]
        venues.setdefault(code, dict(code=code, name=vname.get(code, code), races=[]))["races"].append(races[rid])
    PB.dump(dict(date=date, venues=[venues[k] for k in sorted(venues, key=lambda k: min(r["start"] for r in venues[k]["races"]))],
                 generated_at=PB.now_jst().strftime("%Y-%m-%d %H:%M"), pv=cfg["pv"]), os.path.join(PB.OUT, "pred", f"{date}.json"))
# 公開後の日の成績は、実際に公開した買い目の結果だけを使う（検証の再計算で書き換えない）
keep = [i for i, x in enumerate(stats["daily"]["dates"]) if x < launch]
stats["daily"] = dict(dates=[dates[i] for i in keep], rows={sid: {k: [a[i] for i in keep] for k, a in r.items()} for sid, r in daily.items()})
for f in sorted(glob.glob(os.path.join(PB.OUT, "pred", "*.json"))):
    if os.path.basename(f)[:10] >= launch:
        row = PB.day_row(json.load(open(f)), list(kinds))
        if row:
            PB.upsert_daily(stats, os.path.basename(f)[:10], row)
PB.dump(stats, os.path.join(PB.OUT, "stats.json"))
PB.write_index()
print("done", launch)
