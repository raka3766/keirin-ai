"""取得したデータ（data/raw/day/*.json.gz）を表形式に変換する。
  races_YYYY.csv.gz   … 1行=1レース（場・種目・頭数・グレードなど）
  entries_YYYY.csv.gz … 1行=1選手（車番・選手番号・府県・地区・脚質・着順(1〜3着、それ以外は0)・詳しい出走表の項目）
  pays_YYYY.csv.gz    … 2車単・3連単の払戻（組・円・人気）
"""
import os, re, glob, gzip, json
import pandas as pd
import kj

PARSED = os.path.join(kj.ROOT, "data", "parsed")
Z2H = str.maketrans("０１２３４５６７８９", "0123456789")
REGION = {}
for reg, prefs in {
    "北日本": "北海道 青森 岩手 宮城 秋田 山形 福島",
    "関東": "茨城 栃木 群馬 埼玉 東京 山梨 長野 新潟",
    "南関東": "千葉 神奈川 静岡",
    "中部": "富山 石川 福井 岐阜 愛知 三重",
    "近畿": "滋賀 京都 大阪 兵庫 奈良 和歌山",
    "中国": "鳥取 島根 岡山 広島 山口",
    "四国": "徳島 香川 愛媛 高知",
    "九州": "福岡 佐賀 長崎 熊本 大分 宮崎 鹿児島 沖縄",
}.items():
    for p in prefs.split():
        REGION[p] = reg
STAGES = [("決勝", 6), ("準決", 5), ("特選", 4), ("選抜", 3), ("特予", 2), ("予", 2), ("一般", 1)]


def norm(s):
    return re.sub(r"[\s　]+", "", str(s or ""))


def race_class(sy):
    sy = norm(sy)
    if sy.startswith("Ｓ級") or sy.startswith("S級"):
        return "S"
    if "Ａ級チ" in sy or "A級チ" in sy:
        return "C"          # A級チャレンジ
    if sy.startswith("Ａ級") or sy.startswith("A級"):
        return "A"
    if sy.startswith("Ｌ級") or "ガ" in sy[:4]:
        return "L"          # ガールズ
    return "O"


def stage(sy):
    sy = norm(sy)
    for k, v in STAGES:
        if k in sy:
            return v
    return 0


def yen(s):
    s = re.sub(r"[^\d]", "", str(s or ""))
    return int(s) if s else None


def parse_day(d):
    date, jcd = d["date"], d["jcd"]
    info = d.get("info") or {}
    races, ents, pays = [], [], []
    res = {r["rclblRaceNo"].translate(Z2H).replace("R", ""): r for r in (d.get("result") or {}).get("resultList", [])}
    det = d.get("detail") or {}
    for r in d["card"]["rInfo"]:
        rno = int(r["raceNo"])
        rid = f"{date}{int(jcd):02d}{rno:02d}"
        rr = res.get(str(rno))
        scr = {int(x["syaban"]) for x in (rr or {}).get("kessyaList", []) if str(x.get("syaban", "")).isdigit()}
        top = {}
        kim = {}
        if rr:
            for k in (1, 2, 3):
                for t in rr.get(f"tyakui{k}List", []):
                    if t.get("rclblSyaban"):
                        top.setdefault(int(t["rclblSyaban"]), k)
                        kim[int(t["rclblSyaban"])] = t.get("rclblKimari", "")
            for kind, key in (("ex", "harai2syaList"), ("tri", "harai3renList")):
                for p in rr.get(key, []):
                    if p.get("kumi") and yen(p.get("kingaku")):
                        pays.append(dict(race_id=rid, kind=kind, combo=p["kumi"], yen=yen(p["kingaku"]), pop=yen(p.get("ninki"))))
        dd = {}
        dt_ = det.get(str(rno))
        if dt_:
            for s in dt_.get("sensyuTypeInfo", []):
                dd[int(s["syaban"])] = s
        sy = norm(r["syumoku"])
        n = 0
        for s in r["sInfo"]:
            car = int(s["syaban"])
            if car in scr:
                continue
            n += 1
            x = dd.get(car, {})
            pref = norm(s.get("huken"))
            f = lambda k: (float(x[k]) if x.get(k) not in (None, "", "-") and re.match(r"^-?[\d.]+$", str(x.get(k))) else None)
            ents.append(dict(race_id=rid, car=car, racer=str(s.get("senNo")), name=norm(s.get("senName")), pref=pref,
                             region=REGION.get(pref, "他"), style=norm(s.get("kyaku")), place=top.get(car, 0), kimarite=kim.get(car, ""),
                             kyuhan=x.get("kyuhan"), prev_kyuhan=x.get("prevKyuhan"), age=f("age"), period=f("sotugyouki"),
                             score=f("heikinTokuten"), nige=f("nigeCnt"), makuri=f("makuriCnt"), sasi=f("sasiCnt"), mark=f("markCnt"),
                             back=f("backCnt"), home=f("homeTori"), stt=f("stTori"), win_r=f("syouritu"), t2_r=f("rentairitu2"), t3_r=f("rentairitu3")))
        races.append(dict(race_id=rid, date=f"{date[:4]}-{date[4:6]}-{date[6:]}", jcd=int(jcd), venue=norm(info.get("joName")).replace("競輪場", ""),
                          rno=rno, syumoku=sy, cls=race_class(sy), stage=stage(sy), n=n, start=r.get("stTime", ""), grade=info.get("imgGradeAlt") or "",
                          meet=norm(info.get("raceName")), has_result=bool(rr and top), has_detail=bool(dd)))
    return races, ents, pays


def build(years=None):
    os.makedirs(PARSED, exist_ok=True)
    by = {}
    for f in sorted(glob.glob(os.path.join(kj.RAW, "day", "*.json.gz"))):
        by.setdefault(os.path.basename(f)[:4], []).append(f)
    for y, fs in sorted(by.items()):
        if years and y not in years:
            continue
        R, E, P = [], [], []
        for f in fs:
            a, b, c = parse_day(json.load(gzip.open(f, "rt", encoding="utf-8")))
            R += a; E += b; P += c
        for name, rows in (("races", R), ("entries", E), ("pays", P)):
            pd.DataFrame(rows).to_csv(os.path.join(PARSED, f"{name}_{y}.csv.gz"), index=False)
        print(y, len(R), len(E), len(P), flush=True)
    _write_days({"day/" + os.path.basename(f)[:-8] for fs in by.values() for f in fs})


DAYS = os.path.join(PARSED, "days.txt")


def parsed_days():
    """表に取り込み済みの開催日（day/YYYYMMDD_場コード）"""
    return set(open(DAYS).read().split()) if os.path.exists(DAYS) else set()


def _write_days(keys):
    with open(DAYS, "w") as f:
        f.write("\n".join(sorted(keys)) + "\n")


def update(names):
    """新しく取得した開催日（day/...）だけを年ごとの表に追加する（同じレースは置き換え）"""
    by = {}
    for nm in names:
        d = kj.load(nm)
        if d:
            by.setdefault(nm[4:8], []).append(d)
    dt = {"race_id": str, "racer": str, "combo": str, "kyuhan": str, "prev_kyuhan": str, "kimarite": str}
    n = 0
    for y, recs in by.items():
        R, E, P = [], [], []
        for d in recs:
            a, b, c = parse_day(d)
            R += a; E += b; P += c
        ids = {r["race_id"] for r in R}
        for name, rows in (("races", R), ("entries", E), ("pays", P)):
            f = os.path.join(PARSED, f"{name}_{y}.csv.gz")
            new = pd.DataFrame(rows)
            if os.path.exists(f):
                old = pd.read_csv(f, dtype=dt)
                new = pd.concat([old[~old.race_id.isin(ids)], new], ignore_index=True) if len(new) else old
            new.sort_values("race_id", kind="stable").to_csv(f, index=False)
        n += len(R)
    _write_days(parsed_days() | set(names))
    return n


def load(name):
    fs = sorted(glob.glob(os.path.join(PARSED, f"{name}_*.csv.gz")))
    dt = {"race_id": str, "racer": str, "combo": str, "kyuhan": str, "prev_kyuhan": str, "kimarite": str}
    return pd.concat([pd.read_csv(f, dtype=dt) for f in fs], ignore_index=True)


if __name__ == "__main__":
    import sys
    build(set(sys.argv[1:]) or None)
