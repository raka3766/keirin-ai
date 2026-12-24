"""1時間ごとの自動処理（競輪）。
  1. 直近の終わった開催日を取り込む（結果・払戻）
  2. 今日・明日の開催の出走表（＋詳しい出走表）を取り込み、AIの評価と買い目を公開（発走2分前で固定）
  3. 終わったレースを採点し、成績を更新
"""
import os, json, glob, datetime as dt
import numpy as np
import pandas as pd
import kj, parse, crawl, features, dataset, model as M, strategy as S, publish as PB

LOOKBACK_DAYS = 6
CLOSE_MIN = 2


def months_back(today, days):
    a = today - dt.timedelta(days=days)
    out = {(today.year, today.month), (a.year, a.month)}
    return sorted(out)


def active_meets(c, cals, date):
    """date（YYYY-MM-DD）に開催中の開催"""
    d = dt.date.fromisoformat(date)
    out = []
    for (y, m), cal in cals.items():
        for mt in kj.calendar_meets(cal, y, m):
            s = dt.date.fromisoformat(mt["start"])
            if s <= d < s + dt.timedelta(days=mt["span"]):
                out.append(mt)
    return out


def fetch_day_card(c, mt, date):
    """開催中の開催から、date の出走表（一覧＋詳しい出走表）と結果を取る。詳しい出走表はその日1回だけ取得してキャッシュ。"""
    first = kj.embedded(c.meet(mt["encp"], "PJ0305"))
    cd = first.get("PC0201", {}).get("C0201data", {})
    md = f"{date[5:7]}/{date[8:10]}"
    tok = next((k.get("encParaK") for k in (cd.get("C0201kaisai") or []) if k.get("txtEventDate") == md), None)
    if not tok:
        return None
    sl = first if cd.get("selKaisai") == date.replace("-", "") else kj.embedded(c.meet(tok, "PJ0305"))
    p5 = sl.get("PJ0305")
    if not p5 or not p5.get("rInfo") or str(p5.get("kaisaihi")) != date.replace("-", ""):
        return None
    info = sl.get("PC0201", {}).get("C0201data", {})
    key = f"today/{date.replace('-', '')}_{p5.get('keirinCd')}"
    cache = kj.load(key) or {}
    detail = cache.get("detail", {})
    races = info.get("C0201race") or []
    for k, r in enumerate(races):
        no = str(k + 1)
        if no not in detail and r.get("encParaR"):
            detail[no] = kj.embedded(c.race(r["encParaR"])).get("PJ0315")
    kl = kj.embedded(c.meet(tok, "PJ0306")).get("PJ0306")
    rec = dict(date=date.replace("-", ""), jcd=str(p5.get("keirinCd")), card=p5, result=kl or {"resultList": []},
               info={k: info.get(k) for k in ("raceName", "joName", "imgGradeAlt", "imgKkbnAlt", "C0201racedtl")}, detail=detail)
    kj.save(key, rec)
    return rec


def rider_rows(Dr, win, top3):
    f = lambda x, n=2: (round(float(x), n) if x is not None and x == x else None)
    out = []
    for k, r in enumerate(Dr.itertuples()):
        out.append(dict(num=int(r.car), frame=int(r.car), name=str(r.name), region=str(r.region), pref=str(r.pref), style=str(r.style) if r.style == r.style else "",
                        kyu=(str(r.kyuhan) if isinstance(r.kyuhan, str) else ""), age=f(r.age, 0), score=f(r.score), win=round(float(win[k]), 4),
                        top3=round(float(top3[k]), 4), rate=f(r.h_rate, 3), t3=f(r.h_t3f, 3), runs=int(r.h_n) if r.h_n == r.h_n else 0,
                        days=(int(r.h_days) if r.h_days == r.h_days else None), ln_size=int(r.ln_size), wr=f(r.win_r, 0), t3r=f(r.t3_r, 0)))
    return out


def predict_day(Dd, feats, booster, pay, cfg, date):
    RT = dataset.race_table(Dd)
    mask, num = RT["mask"], RT["num"]
    sc = np.zeros(mask.shape)
    sc[RT["ridx"], RT["slot"]] = booster.predict(Dd[feats].values.astype(np.float32))
    cand, win, top3 = S.candidates(sc, mask, cfg["temps"], tuple(S.KS))
    T = RT["T"]
    race = dict(n=mask.sum(1).astype(np.float32), cls=T["cls"].values.astype(np.float32), surf=T["stage"].values.astype(np.float32),
                dist=T["jcd"].values.astype(np.float32))
    rid = S.rider_arrays(Dd)
    odds = {k: pay[k].predict(S.payout_features(k, cand[k][0], cand[k][1], win, race, rid=rid)).reshape(cand[k][0].shape) for k in pay}
    for k, ab in (cfg.get("blend") or {}).items():          # 着順モデルの確率を推定オッズと合わせて補正し、確率の高い順に並べ直す
        idx, P = cand[k]
        q = S.blend(P, odds[k], ab)
        o = np.argsort(-q, axis=1, kind="stable")
        cand[k] = (np.take_along_axis(idx, o, 1), np.take_along_axis(q, o, 1))
        odds[k] = np.take_along_axis(odds[k], o, 1)
    info = Dd.groupby("race_id", sort=False).first()
    out = {}
    for i, (rid, Dr) in enumerate(Dd.groupby("race_id", sort=False)):
        n = int(mask[i].sum())
        h = info.loc[rid]
        riders = rider_rows(Dr, win[i], top3[i])
        summary, comment = PB.race_comment(None, riders, win[i][:n], top3[i][:n])
        r = dict(id=rid, rno=int(h["rno"]), rname=str(h["syumoku"]), start=str(h["start"]), grade=str(h["grade"]), cond=str(h["meet"]), n=n,
                 conf=PB.conf_rank(float(win[i].max())), fav=int(num[i][int(win[i].argmax())]), horses=riders, summary=summary, comment=comment,
                 picks={}, why={}, top={})
        for k in S.KS:
            idx, P = cand[k]
            r["top"][k] = [dict(c=PB.combo_str(k, M.COMBOS[k][idx[i, j]], num[i]), p=round(float(P[i, j]), 4), o=round(float(odds[k][i, j]), 1)) for j in range(8)]
        for st in cfg["strategies"]:
            idx, P = cand[st["kind"]]
            picks, near = PB.make_picks(st, idx[i], P[i], odds[st["kind"]][i], float(win[i].max()), n, num[i])
            r["picks"][st["id"]] = picks
            r["why"][st["id"]] = PB.pick_comment(st, picks, near)
        out[rid] = r
    return out


def results_from(rec):
    """取得した結果一覧 → {race_id: (payouts, order, scratched)}"""
    races, ents, pays = parse.parse_day(rec)
    E = pd.DataFrame(ents)
    out = {}
    for r in races:
        if not r["has_result"]:
            continue
        rid = r["race_id"]
        e = E[E.race_id == rid] if len(E) else E
        order = [int(x) for x in e[e.place > 0].sort_values("place").car.values[:3]]
        p = {}
        for x in pays:
            if x["race_id"] == rid:
                p.setdefault(parse_kind(x["kind"]), []).append((x["combo"], int(x["yen"])))
        out[rid] = (p, order, set(), {int(c): int(pl) for c, pl in zip(e.car, e.place)})
    return out


def parse_kind(k):
    return dataset.PAYKIND.get(k, k)


def minutes_to(date, start, now):
    try:
        t = dt.datetime.strptime(f"{date} {start}", "%Y-%m-%d %H:%M").replace(tzinfo=PB.JST)
    except ValueError:
        return 9999
    return (t - now).total_seconds() / 60


def main():
    now = PB.now_jst()
    today = now.date()
    # 当日用キャッシュ（詳しい出走表）は3日分だけ残す
    old = (today - dt.timedelta(days=3)).strftime("%Y%m%d")
    for f in glob.glob(os.path.join(kj.RAW, "today", "*.json.gz")):
        if os.path.basename(f)[:8] < old:
            os.remove(f)
    c = kj.Client()
    cals = {(y, m): c.calendar(y, m) for y, m in months_back(today + dt.timedelta(days=1), LOOKBACK_DAYS)}
    # 1. 直近の終わった開催日（結果のある日）を取り込む
    new = []
    done = parse.parsed_days()
    have = lambda nm: nm in done or kj.exists(nm)
    for (y, m), cal in cals.items():
        for mt in kj.calendar_meets(cal, y, m):
            s = dt.date.fromisoformat(mt["start"])
            if s + dt.timedelta(days=mt["span"]) <= today - dt.timedelta(days=LOOKBACK_DAYS) or s >= today:
                continue
            days = [str(s + dt.timedelta(days=k)).replace("-", "") for k in range(mt["span"])]
            if all(have(f"day/{d}_{mt['jcd']}") for d in days if d < today.strftime("%Y%m%d")):
                continue
            try:
                new += crawl.crawl_meet(c, mt["encp"], False, today.strftime("%Y%m%d"), have)
            except Exception as e:
                print("meet failed", mt["venue"], e)
    if new:
        parse.update(new)
    print("new past days", len(new), "requests", c.n)
    # 2. 今日・明日の出走表
    recs = {}
    for date in (str(today), str(today + dt.timedelta(days=1))):
        for mt in active_meets(c, cals, date):
            try:
                rec = fetch_day_card(c, mt, date)
            except Exception as e:
                print("card failed", date, mt["venue"], e)
                rec = None
            if rec:
                recs.setdefault(date, []).append(rec)
    print("cards", {d: len(v) for d, v in recs.items()}, "requests", c.n)
    booster, pay, cfg = PB.load_models()
    feats = cfg["feats"]
    R, E = [], []
    for date, rs in recs.items():
        for rec in rs:
            a, b, _ = parse.parse_day(dict(rec, result={"resultList": []}))   # 予想は結果を見ずに作る
            R += a; E += b
    extra = (pd.DataFrame(R), pd.DataFrame(E)) if R else None
    D, feats0 = features.build(extra)
    assert feats0 == feats, "特徴量の定義がモデルと一致しません"
    kinds = {st["id"]: st["kind"] for st in cfg["strategies"]}
    sids = list(kinds)
    stats = json.load(open(os.path.join(PB.OUT, "stats.json")))
    changed = False
    recent = sorted({os.path.basename(f)[:10] for f in glob.glob(os.path.join(PB.OUT, "pred", "*.json"))
                     if os.path.basename(f)[:10] >= str(today - dt.timedelta(days=LOOKBACK_DAYS))})
    for date in sorted(set(recs) | set(recent)):
        path = os.path.join(PB.OUT, "pred", f"{date}.json")
        day = json.load(open(path)) if os.path.exists(path) else dict(date=date, venues=[])
        before = json.dumps(day, sort_keys=True)
        old = {r["id"]: r for v in day["venues"] for r in v["races"]}
        vname = {v["code"]: v["name"] for v in day["venues"]}
        if date in recs and extra is not None:
            ids = set(extra[0][extra[0].date == date].race_id)
            Dd = D[D.race_id.isin(ids)]
            fresh = predict_day(Dd, feats, booster, pay, cfg, date) if len(Dd) else {}
            for rid, r in fresh.items():
                o = old.get(rid)
                if o and ("result" in o or minutes_to(date, o["start"], now) <= CLOSE_MIN):
                    continue
                old[rid] = r
            for rec in recs[date]:
                vname[f"{int(rec['jcd']):02d}"] = parse.norm(rec["info"].get("joName")).replace("競輪場", "")
                for rid, (pays, order, scr, places) in results_from(rec).items():
                    r = old.get(rid)
                    if r and "result" not in r:
                        PB.apply_result(r, kinds, pays, order, scr)
                        for h in r["horses"]:
                            h["place"] = places.get(h["num"], 0)
        # 過去日の採点（取り込んだ確定データから）
        dd = os.path.join(kj.RAW, "day")
        for f in glob.glob(os.path.join(dd, f"{date.replace('-', '')}_*.json.gz")):
            rec = json.load(__import__("gzip").open(f, "rt", encoding="utf-8"))
            for rid, (pays, order, scr, places) in results_from(rec).items():
                r = old.get(rid)
                if r and "result" not in r:
                    PB.apply_result(r, kinds, pays, order, scr)
                    for h in r["horses"]:
                        h["place"] = places.get(h["num"], 0)
        venues = {}
        for rid in sorted(old):
            code = rid[8:10]
            v = venues.setdefault(code, dict(code=code, name=vname.get(code, code), races=[]))
            v["races"].append(old[rid])
        day["venues"] = [venues[k] for k in sorted(venues, key=lambda k: min(r["start"] for r in venues[k]["races"]))]
        if not day["venues"]:
            continue
        if json.dumps(day, sort_keys=True) != before:
            day["generated_at"] = now.strftime("%Y-%m-%d %H:%M")
            PB.dump(day, path)
            changed = True
        row = PB.day_row(day, sids)
        if row and date >= cfg["launch_date"]:
            PB.upsert_daily(stats, date, row)
    if changed:
        PB.dump(stats, os.path.join(PB.OUT, "stats.json"))
        PB.write_index()
    print("changed" if changed else "no change", "requests", c.n)


if __name__ == "__main__":
    main()
