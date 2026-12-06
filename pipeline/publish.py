"""予想JSONの生成（AI評価・買い目・理由コメント）、結果による採点、成績集計（競輪）。"""
import os, json, glob, datetime as dt
import numpy as np
import lightgbm as lgb
import model as M, strategy as S, kj

ROOT = kj.ROOT
OUT = os.path.join(ROOT, "docs", "data")
MODELS = os.path.join(ROOT, "models")
CONF = [("S", 0.50), ("A", 0.38), ("B", 0.28), ("C", 0.0)]      # 本命選手の1着確率
JST = dt.timezone(dt.timedelta(hours=9))
FILL_KEYS = ("fill", "fev", "fpmin")


def now_jst():
    return dt.datetime.now(JST)


def conf_rank(p):
    for r, th in CONF:
        if p >= th:
            return r


def load_models():
    cfg = json.load(open(os.path.join(MODELS, "config.json")))
    booster = lgb.Booster(model_file=os.path.join(MODELS, "model.txt"))
    pay = {k: lgb.Booster(model_file=os.path.join(MODELS, f"payout_{k}.txt")) for k in S.KS
           if os.path.exists(os.path.join(MODELS, f"payout_{k}.txt"))}
    return booster, pay, cfg


def combo_str(kind, horses, nums):
    """枠index の組 → 車番の文字列（2車単・3連単は着順どおり）"""
    ns = [int(nums[h]) for h in horses]
    if kind not in S.ORDERED:
        ns = sorted(ns)
    return "-".join(str(x) for x in ns)


# ---------------- コメント ----------------
def rider_note(h, field):
    good, bad = [], []
    rs = sorted([x["rate"] for x in field if x["rate"] is not None], reverse=True)
    if h["rate"] is not None and rs:
        rk = rs.index(h["rate"]) + 1
        if rk == 1:
            good.append("相手関係を加味したレーティングがメンバー1位")
        elif rk <= 2:
            good.append(f"レーティングがメンバー{rk}位")
        elif rk >= len(rs) - 1 and len(rs) >= 6:
            bad.append("レーティングは下位")
    if h["score"]:
        ss = sorted([x["score"] for x in field if x["score"]], reverse=True)
        if ss and h["score"] >= ss[0]:
            good.append(f"競走得点{h['score']:.2f}はメンバー最上位")
    if h["t3"] is not None and h["runs"] >= 5:
        if h["t3"] >= 0.6:
            good.append(f"直近の3連対率{h['t3'] * 100:.0f}%と好調")
        elif h["t3"] <= 0.2:
            bad.append(f"直近の3連対率{h['t3'] * 100:.0f}%")
    if h["ln_size"] >= 3:
        good.append(f"同地区（{h['region']}）{int(h['ln_size'])}車のラインになりそう")
    elif h["ln_size"] == 1:
        bad.append("同地区の仲間がおらず単騎の可能性")
    if h["days"] is not None and h["days"] >= 60:
        bad.append(f"{h['days']}日ぶりの出走")
    if h["runs"] == 0:
        bad.append("過去の成績データがない")
    return good, bad


def race_comment(race, horses, win, top3, mkt=None, win0=None):
    """戻り値: (一行要約, [(見出し, 本文), ...])"""
    order = [int(x) for x in np.argsort(-win)]
    f, r2, r3 = order[0], order[1], order[2]
    nm = lambda k: f"{horses[k]['num']}番{horses[k]['name']}"
    pm = float(win[f])
    h = horses[f]
    good, bad = rider_note(h, horses)
    s1 = f"{nm(f)}（{h['region']}・{h['style'] or '-'}{'・' + h['kyu'] if h.get('kyu') else ''}）。1着確率{pm * 100:.0f}%、3着以内{float(top3[f]) * 100:.0f}%。"
    s1 += ("根拠は" + "、".join(good[:4]) + "。") if good else "突出した材料はないが、総合力で最上位の評価。"
    if bad:
        s1 += "不安材料は" + "、".join(bad[:2]) + "。"
    parts = [("本命", s1)]
    s2 = ""
    for k in (r2, r3):
        g, w = rider_note(horses[k], horses)
        s2 += f"{nm(k)}は1着{float(win[k]) * 100:.0f}%・3着以内{float(top3[k]) * 100:.0f}%" + ("。" + "、".join(g[:2]) if g else "") + ("。ただし" + w[0] if w else "") + "。"
    parts.append(("相手", s2))
    # ライン（同地区のまとまり）の見立て
    groups = {}
    for k, x in enumerate(horses):
        groups.setdefault(x["region"], []).append(k)
    lines = sorted(groups.items(), key=lambda kv: -sum(float(win[k]) for k in kv[1]))
    desc = []
    for reg, ks in lines[:3]:
        ks = sorted(ks, key=lambda k: (0 if horses[k]["style"] in ("逃", "両") else 1, -float(win[k])))
        desc.append(f"{reg}（" + "→".join(str(horses[k]["num"]) for k in ks) + f"、1着合計{sum(float(win[k]) for k in ks) * 100:.0f}%）")
    parts.append(("ライン", "同じ地区どうしで連携すると仮定した並びは " + "、".join(desc) + "。先頭は逃・両の選手、続いて成績順の推定で、実際の並びとは異なることがあります。"))
    leads = [k for k, x in enumerate(horses) if x["style"] == "逃"]
    warn = []
    if len(leads) >= 3:
        warn.append(f"逃げ脚質が{len(leads)}人いて主導権争いが激しくなりそう")
    elif len(leads) == 0:
        warn.append("逃げ脚質がおらずスローな展開もありうる")
    if len(horses) == 9:
        warn.append("9車立てで紛れやすい")
    if warn:
        parts.append(("注意点", "。".join(warn) + "。"))
    if pm >= 0.50:
        v, short = "本命の信頼度が高い。相手を絞って勝負できる。", "堅い"
    elif pm >= 0.38:
        v, short = "本命サイド優勢。相手は手広く。", "本命優勢"
    elif pm >= 0.28:
        v, short = "上位は拮抗。点数を広げるか2車単で。", "やや混戦"
    else:
        v, short = "混戦で波乱含み。見送りか、少額で手広く。", "混戦"
    parts.append(("結論", v))
    return f"本命{h['num']}番{h['name']} {pm * 100:.0f}%・相手{horses[r2]['num']}番・{short}", parts


def zone_text(st):
    od = "推定オッズ"
    parts = []
    if "omin" in st and st.get("omax", 1e9) < 1e8:
        parts.append(f"{od}{st['omin']:g}〜{st['omax']:g}倍")
    elif "omin" in st:
        parts.append(f"{od}{st['omin']:g}倍以上")
    if st.get("pmin"):
        parts.append(f"AI確率{st['pmin'] * 100:g}%以上")
    if "ev" in st:
        parts.append(f"期待値{st['ev']:.2f}以上")
    if st.get("pmax", (0, 1))[0] > 0:
        parts.append(f"本命選手の1着確率{st['pmax'][0] * 100:g}%以上のレース")
    return "・".join(parts) or "確率の高い順"


def pick_comment(st, picks, near=None, odds_at=None):
    zone = zone_text(st)
    od = "推定オッズ"
    aim = st.get("aim", "")
    need = st.get("fill") or st.get("min_pts") or 1
    if not picks:
        no_core = near is None or ("ev" in st and near[1] * near[2] < st["ev"]) or (st.get("pmin") and near[1] < st["pmin"])
        why = "基準を満たす買い目がない" if no_core or need == 1 else f"基準を満たす買い目はあるが{need}点そろわない"
        d = (aim + "。" if aim else "") + f"このタイプの基準は「{zone}」" + (f"で、1レース{need}点以上そろえて買う" if need > 1 else "") + "。"
        if near:
            d += f"このレースで最も基準に近い買い目は{near[0]}（AI確率{near[1] * 100:.1f}%・{od}{near[2]:.1f}倍・期待値{near[1] * near[2]:.2f}）。{why}ため見送り。"
        d += "無理に買うと長期の回収率が下がるため、買わないのもこのタイプの予想のうち。"
        return dict(s=f"見送り：{why}（基準：{zone}）。", d=d)
    core = [x for x in picks if x.get("m", 1)] or picks
    sub = [x for x in picks if not x.get("m", 1)]
    one = lambda x: f"{x['c']}（確率{x['p'] * 100:.1f}%・{x['o']:.1f}倍・期待値{x['p'] * x['o']:.2f}）"
    multi = False
    tot = min(sum(x["p"] for x in picks), 0.99) if not multi else 1 - np.prod([1 - x["p"] for x in picks])
    exp = sum(x["p"] * x["o"] for x in picks) / len(picks)
    lo, hi = min(x["o"] for x in picks), max(x["o"] for x in picks)
    t = core[0]
    s = f"本線{t['c']}は確率{t['p'] * 100:.1f}%・{t['o']:.1f}倍（期待値{t['p'] * t['o']:.2f}）。計{len(picks)}点で的中見込み{tot * 100:.0f}%。"
    d = (aim + "。" if aim else "") + f"本線の基準は「{zone}」。本線は" + "、".join(one(x) for x in core[:5]) + (f"、ほか{len(core) - 5}点" if len(core) > 5 else "") + "。"
    if sub:
        d += "押さえは同じ狙いの範囲から" + ("期待値" if st.get("by") == "ev" else "確率") + "の高い順に" + "、".join(one(x) for x in sub[:5]) + (f"、ほか{len(sub) - 5}点" if len(sub) > 5 else "") + "。"
    d += f"合計{len(picks)}点で、どれかが当たる確率は約{tot * 100:.0f}%。当たれば100円あたり{lo * 100:,.0f}〜{hi * 100:,.0f}円の払戻（{od}）。均等に買った場合の期待回収率は約{exp * 100:.0f}%。"
    d += "オッズは過去の払戻から推定した値です。購入前に実際のオッズを確認してください。"
    return dict(s=s, d=d)


# ---------------- 予想JSON ----------------
def core_of(st):
    return {k: v for k, v in st.items() if k not in FILL_KEYS}


def make_picks(st, idx, P, O, pmax, n_run, nums):
    """1レースぶん（idx,P,O は (K,)）の買い目リストと、見送り時の最も近い買い目"""
    P2, O2 = P[None, :], O[None, :]
    mask = S.tickets(P2, O2, st, np.array([pmax]), np.array([n_run]))[0]
    core = S.tickets(P2, O2, core_of(st), np.array([pmax]), np.array([n_run]))[0]
    sel = np.flatnonzero(mask)
    key = (P[sel] * O[sel] if st.get("by") == "ev" else P[sel]) + 1e6 * core[sel]
    sel = sel[np.argsort(-key)]
    hz = M.COMBOS[st["kind"]]
    picks = [dict(c=combo_str(st["kind"], hz[idx[j]], nums), p=round(float(P[j]), 4), o=round(float(O[j]), 1), m=int(core[j])) for j in sel]
    ok = (P >= st.get("pmin", 0)) & (P > 0) & (O >= st.get("omin", 0)) & (O < st.get("omax", 1e12))
    near = None
    if ok.any():
        j = int(np.argmax(np.where(ok, P * O, -1)))
        near = (combo_str(st["kind"], hz[idx[j]], nums), float(P[j]), float(O[j]))
    return picks, near


def apply_result(race, kinds, payouts, order, scratched=()):
    """payouts: {kind: [(馬番の組 "1-2", 円)]}。order: 着順どおりの馬番（上位3頭）。買い目は変えず結果だけ書く。"""
    res = dict(order=order, pay={k: [[c, y] for c, y in v] for k, v in payouts.items()}, hits={}, cost={})
    for sid, picks in race.get("picks", {}).items():
        kind = kinds.get(sid)
        if not kind or not picks:
            continue
        live = [p["c"] for p in picks if not any(int(x) in scratched for x in p["c"].split("-"))]
        res["cost"][sid] = len(live)
        won = [(c, y) for c, y in payouts.get(kind, []) if c in live]
        if won:
            res["hits"][sid] = dict(combo=[c for c, _ in won], pay=int(sum(y for _, y in won)))
    race["result"] = res


def day_row(day, sids):
    rows = {sid: [0, 0, 0, 0] for sid in sids}
    got = 0
    for v in day["venues"]:
        for r in v["races"]:
            res = r.get("result")
            if not res:
                continue
            got += 1
            for sid, c in res["cost"].items():
                if sid in rows and c:
                    q = rows[sid]
                    q[0] += 1; q[1] += c
                    if sid in res["hits"]:
                        q[2] += 1; q[3] += res["hits"][sid]["pay"]
    return rows if got else None


def upsert_daily(stats, date, row):
    dl = stats["daily"]
    if date in dl["dates"]:
        i = dl["dates"].index(date)
    else:
        dl["dates"].append(date)
        order = np.argsort(dl["dates"])
        dl["dates"] = [dl["dates"][k] for k in order]
        for sid in dl["rows"]:
            for k in ("races", "bets", "hits", "ret"):
                a = dl["rows"][sid][k] + [0]
                dl["rows"][sid][k] = [a[j] for j in order]
        i = dl["dates"].index(date)
    for sid, (a, b, c, d) in row.items():
        q = dl["rows"].setdefault(sid, {k: [0] * len(dl["dates"]) for k in ("races", "bets", "hits", "ret")})
        q["races"][i], q["bets"][i], q["hits"][i], q["ret"][i] = a, b, c, d


def write_index():
    ds = sorted((os.path.basename(f)[:10] for f in glob.glob(os.path.join(OUT, "pred", "*.json"))), reverse=True)
    today = now_jst().strftime("%Y-%m-%d")
    past = [d for d in ds if d <= today]
    nxt = sorted(d for d in ds if d >= today)
    json.dump(dict(dates=ds, latest=(nxt[0] if nxt else (past[0] if past else None)), generated_at=now_jst().strftime("%m/%d %H:%M")),
              open(os.path.join(OUT, "index.json"), "w"), ensure_ascii=False)


def dump(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w"), ensure_ascii=False, separators=(",", ":"))
