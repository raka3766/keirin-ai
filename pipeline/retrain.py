"""週次の再学習: 最新の結果まで含めた全データで着順モデルを学習し直す。
  ラウンド数・温度・配当推定モデル・買い目の設定は、検証で決めた値（models/config.json）をそのまま使う。
  usage: python retrain.py
"""
import os, json
import numpy as np
import features, dataset, model as M, publish as PB
from train import PARAMS

D, feats = features.build()
cfg = json.load(open(os.path.join(PB.MODELS, "config.json")))
assert feats == cfg["feats"], "特徴量の定義がモデルと一致しません"
RT = dataset.race_table(D)
vr = RT["T"].valid.values
rows = vr[RT["ridx"]]
new = np.cumsum(vr) - 1
params = cfg.get("params", PARAMS)
m = M.train(D[feats].values.astype(np.float32)[rows], RT["top3"][vr], RT["mask"][vr], new[RT["ridx"][rows]], RT["slot"][rows],
            feats=feats, rounds=cfg["rounds"], params=dict(params, num_threads=int(os.environ.get("KEIRIN_THREADS", 4))))
m.save_model(os.path.join(PB.MODELS, "model.txt"))
d = RT["T"].date.values[vr]
cfg.update(params=params, model_tag="v" + str(d.max()).replace("-", ""), train_races=int(vr.sum()))
json.dump(cfg, open(os.path.join(PB.MODELS, "config.json"), "w"), ensure_ascii=False)
# 画面の「モデル更新日」も合わせる
sp = os.path.join(PB.OUT, "stats.json")
if os.path.exists(sp):
    stats = json.load(open(sp))
    stats["updated"] = str(d.max())
    stats["model"].update(train_to=str(d.max()), train_races=int(vr.sum()))
    PB.dump(stats, sp)
print("retrained", cfg["model_tag"], int(vr.sum()))
