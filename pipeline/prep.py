"""検証の下ごしらえ: ウォークフォワード予測から、券種ごとの買い目候補・的中位置・推定オッズをそろえる。
  オッズは過去の払戻（的中した組の配当）から推定する（実オッズは使わない）。配当推定もブロックごとのウォークフォワード。
"""
import os, pickle
import numpy as np
import model as M, strategy as S, dataset

SCRATCH = os.environ.get("KEIRIN_SCRATCH", "/tmp")
KINDS = ["umatan", "tierce"]


def race_info(T, mask):
    return dict(n=mask.sum(1).astype(np.float32), cls=T["cls"].values.astype(np.float32), surf=T["stage"].values.astype(np.float32),
                dist=T["jcd"].values.astype(np.float32))


def main():
    W = pickle.load(open(os.path.join(SCRATCH, "kwf.pkl"), "rb"))
    D, _ = pickle.load(open(os.path.join(SCRATCH, "kD.pkl"), "rb"))
    T, mask = W["T"], W["mask"]
    use = W["valid"] & ~np.isnan(W["scores"]).all(1)
    rid = S.rider_arrays(D)[use]
    del D
    T = T[use].reset_index(drop=True)
    sc, mask, num = np.nan_to_num(W["scores"][use]), mask[use], W["num"][use]
    cand, win, top3p = S.candidates(sc, mask, W["temps"], KINDS)
    race = race_info(T, mask)
    pay = dataset.payout_index(T, num, KINDS)
    hits = {k: S.hit_positions(cand[k][0], pay[k]) for k in KINDS}
    edges = [e for e in W["edges"] if e != "9999"]
    blocks = np.searchsorted(np.array(edges), T.date.values, side="right")       # 0..len(edges)
    odds = {}
    for k in KINDS:
        idx, P = cand[k]
        K = idx.shape[1]
        X = S.payout_features(k, idx, P, win, race, rid=rid)
        hr, hp, hy = hits[k]
        est = np.zeros(idx.shape, dtype=np.float32)
        for b in range(2, blocks.max() + 1):
            tr = blocks[hr] < b
            if tr.sum() < 500:
                continue
            blk = np.flatnonzero(blocks == b)
            if not len(blk):
                continue
            bst = S.train_payout(k, X[hr[tr] * K + hp[tr]], hy[tr])
            est[blk] = bst.predict(X.reshape(len(T), K, -1)[blk].reshape(len(blk) * K, -1)).reshape(len(blk), K)
            if b == blocks.max():
                bst.save_model(os.path.join(SCRATCH, f"kpay_blind_{k}.txt"))
        odds[k] = est
        te = blocks[hr] == blocks.max()
        pred = est[hr[te], hp[te]] * 100
        print(k, "hits in candidates (test) %d / %d" % (te.sum(), int((blocks == blocks.max()).sum())),
              "mean pay %.0f est %.0f corr(log) %.3f" % (hy[te].mean(), pred.mean(), np.corrcoef(np.log(hy[te]), np.log(np.maximum(pred, 1)))[0, 1]), flush=True)
    # 確率の補正（着順モデル＋推定オッズ）。これもブロックごとに、それより前のブロックだけで重みを決める
    q, ab = {}, {}
    ok = np.ones(len(T), dtype=bool)
    for k in KINDS:
        P, O = cand[k][1], odds[k]
        hr, hp, _ = hits[k]
        has = (O > 0).any(1)
        q[k] = np.zeros_like(P)
        for b in range(blocks.max() + 2):
            tr = has[hr] & (blocks[hr] < b)
            if tr.sum() < 3000:
                continue
            w = S.fit_blend(P, O, hr[tr], hp[tr])
            if b > blocks.max():
                ab[k] = w                                  # 本番用: 全ブロックで決めた重み
                break
            blk = blocks == b
            q[k][blk] = S.blend(P[blk], O[blk], w)
            h = blk[hr]
            nl = lambda X: -np.log(np.maximum(X[hr[h], hp[h]] / P[hr[h]].sum(1), 1e-12)).mean()
            print(k, "block", b, "a,b = %.3f %.3f" % tuple(w), "nll %.4f -> %.4f" % (nl(P), nl(q[k])), flush=True)
        ok &= q[k].any(1)
    pickle.dump(dict(T=T, cand=cand, odds=odds, hits=hits, q=q, blend=ab, win=win, top3=top3p, mask=mask, num=num, blocks=blocks, edges=edges,
                     has_odds=ok, TE0=W["TE0"], rid=rid), open(os.path.join(SCRATCH, "kprep.pkl"), "wb"), protocol=4)


if __name__ == "__main__":
    main()
