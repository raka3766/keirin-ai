"""時系列ウォークフォワード学習（競輪）。
  ブロックkの予測は「そのブロックより前」のデータだけで学習したモデルが出す。
  usage: KEIRIN_SCRATCH=... python train.py TE0     例) python train.py 2026-09-01
"""
import sys, os, pickle, time
import numpy as np
import features, dataset, model as M

SCRATCH = os.environ.get("KEIRIN_SCRATCH", "/tmp")
PARAMS = dict(learning_rate=0.05, num_leaves=63, min_data_in_leaf=100)     # 本番モデル（finalize.py）も同じ設定
EDGES = ["2025-04-01", "2025-07-01", "2025-10-01", "2026-01-01", "2026-04-01", "2026-07-01"]


def main(TE0):
    D, feats = features.build()
    pickle.dump((D, feats), open(os.path.join(SCRATCH, "kD.pkl"), "wb"), protocol=4)
    RT = dataset.race_table(D)
    T, mask, top3, ridx, slot = RT["T"], RT["mask"], RT["top3"], RT["ridx"], RT["slot"]
    X = D[feats].values.astype(np.float32)
    d, v = T.date.values, T.valid.values
    edges = [e for e in EDGES if d.min() < e < TE0] + [TE0, "9999"]
    par = dict(PARAMS, num_threads=int(os.environ.get("KEIRIN_THREADS", 3)))
    print("races", v.sum(), d.min(), d.max(), "feats", len(feats), "edges", edges, flush=True)

    def sub(rm):
        rows = rm[ridx]
        new = np.cumsum(rm) - 1
        return X[rows], top3[rm], mask[rm], new[ridx[rows]], slot[rows]

    lo, hi = edges[-3], edges[-2]
    t = time.time()
    m_last = M.train(*sub(v & (d < lo)), valid=sub(v & (d >= lo) & (d < hi)), feats=feats, params=par, rounds=3000)
    rounds = max(m_last.best_iteration, 50)
    print("rounds", rounds, "pl %.5f" % m_last.best_score["valid_0"]["pl"], round(time.time() - t), "s", flush=True)
    scores = np.full(mask.shape, np.nan)
    for k in range(len(edges) - 1):
        lo, hi = edges[k], edges[k + 1]
        blk = (d >= lo) & (d < hi)
        mk = m_last if lo == edges[-3] else M.train(*sub(v & (d < lo)), feats=feats, rounds=rounds, params=par)
        rows = blk[ridx]
        scores[ridx[rows], slot[rows]] = mk.predict(X[rows])
        if lo == TE0:
            mk.save_model(os.path.join(SCRATCH, "kmodel_blind.txt"))
        print("block", lo, "train", (v & (d < lo)).sum(), flush=True)
    oof = v & (d >= edges[0]) & (d < TE0)
    s0 = np.nan_to_num(scores)
    temps = M.fit_temps(s0[oof], top3[oof], mask[oof])
    print("temps", [round(x, 3) for x in temps], flush=True)
    pickle.dump(dict(scores=scores, T=T, mask=mask, top3=top3, num=RT["num"], temps=temps, feats=feats, rounds=rounds, edges=edges, TE0=TE0,
                     valid=v, params=PARAMS), open(os.path.join(SCRATCH, "kwf.pkl"), "wb"), protocol=4)
    for nm, msk in (("oof", oof), ("test", v & (d >= TE0))):
        s, t3, mk_ = s0[msk], top3[msk], mask[msk]
        p1 = M._stage_probs(s * temps[0], mk_)
        fav = p1.argmax(1)
        r = np.arange(len(s))
        car1 = (t3[:, 0] == 0).mean()
        pr = M.all_probs(s, mk_, temps, kinds=("tierce",))
        tri_top = np.argsort(-pr["tierce"], 1)
        hit = np.array([M.PERM3[tri_top[i, :10]].tolist().count(list(t3[i])) for i in range(len(s))]) > 0
        print(nm, len(s), "nll1 %.4f" % -np.log(np.maximum(p1[r, t3[:, 0]], 1e-12)).mean(), "win_acc %.4f" % (fav == t3[:, 0]).mean(),
              "fav_top3 %.4f" % (t3 == fav[:, None]).any(1).mean(), "tri_top10 %.4f" % hit.mean(),
              "uniform_nll1 %.4f" % np.log(mk_.sum(1)).mean(), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
