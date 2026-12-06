"""KEIRIN.JP からの取得（JKAの許可にもとづく）。
ページに埋め込まれたデータ（jsonData）だけを使い、1リクエストずつ間隔を空けて取得する。"""
import re, json, time, gzip, os, http.cookiejar, urllib.request, urllib.parse

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RAW = os.path.join(ROOT, "data", "raw")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
BASE = "https://keirin.jp"
INTERVAL = float(os.environ.get("KJ_INTERVAL", "1.2"))   # リクエスト間隔（秒）


class Client:
    def __init__(self):
        self.cj = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
        self.last = 0.0
        self.n = 0

    def _req(self, path, data=None, ref=None):
        wait = INTERVAL - (time.time() - self.last)
        if wait > 0:
            time.sleep(wait)
        h = {"User-Agent": UA}
        if ref:
            h["Referer"] = BASE + ref
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        for k in range(4):
            try:
                self.last = time.time()
                self.n += 1
                r = self.op.open(urllib.request.Request(BASE + path, data=body, headers=h), timeout=60)
                return r.read().decode("utf-8", errors="replace")
            except Exception as e:
                code = getattr(e, "code", None)
                if code in (404, 302, 500):
                    return None
                time.sleep(5 * (k + 1))
        return None

    def calendar(self, y, m):
        return self._req(f"/pc/raceschedule?scyy={y}&scym={m:02d}")

    def meet(self, encp, disp):
        return self._req("/pc/racelist", {"encp": encp, "disp": disp}, "/pc/raceschedule")

    def race(self, encp):
        return self._req("/pc/racelive", {"encp": encp}, "/pc/racelist")


def grab(s):
    dep = 0
    for k, ch in enumerate(s):
        if ch == "{":
            dep += 1
        elif ch == "}":
            dep -= 1
            if dep == 0:
                return s[:k + 1]
    return None


def embedded(page):
    """ページ内の jsonData["XXXX"] = {...} をすべて取り出す"""
    out = {}
    for m in re.finditer(r"""jsonData\[['"](\w+)['"]\]\s*=\s*""", page or ""):
        s = grab(page[m.end():])
        if s:
            try:
                out[m.group(1)] = json.loads(s)
            except ValueError:
                pass
    return out


def meet_links(cal):
    """カレンダー → [(encp, dkbn)]"""
    return re.findall(r'data-pprm-href="/pc/racelist" data-pprm-encp="([^"]+)" data-pprm-dkbn="(\d)"', cal or "")


def save(name, obj):
    p = os.path.join(RAW, name + ".json.gz")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def load(name):
    p = os.path.join(RAW, name + ".json.gz")
    return json.load(gzip.open(p, "rt", encoding="utf-8")) if os.path.exists(p) else None


def exists(name):
    return os.path.exists(os.path.join(RAW, name + ".json.gz"))


def calendar_meets(cal, y, m):
    """カレンダー → [dict(jcd, venue, start='YYYY-MM-DD', span, encp, dkbn)]（月をまたぐ開催は月内の部分だけ）"""
    import datetime as dt
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", cal or "", flags=re.S):
        if "data-pprm-encp" not in row:
            continue
        nm = re.search(r"jyosellinfo\?jocd=(\d+)[^>]*>\s*([^<\s]+)", row)
        day = 1
        for cls, span, body in re.findall(r'<td class="(td_day[^"]*)"(?:\s+colspan="(\d+)")?[^>]*>(.*?)</td>', row, flags=re.S):
            span = int(span or 1)
            mm = re.search(r'data-pprm-encp="([^"]+)" data-pprm-dkbn="(\d)"', body)
            if mm and nm:
                out.append(dict(jcd=int(nm.group(1)), venue=nm.group(2), start=str(dt.date(y, m, day)), span=span, encp=mm.group(1), dkbn=mm.group(2)))
            day += span
    return out
