(() => {
  const $ = (s) => document.querySelector(s);
  const el = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstChild; };
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const yen = (n) => Math.round(n).toLocaleString("ja-JP");
  const pct = (x, d = 0) => (x * 100).toFixed(d) + "%";
  const store = { get(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } }, set(k, v) { try { localStorage.setItem(k, v); } catch {} } };
  const WD = "日月火水木金土";
  const dlabel = (d, long) => { const t = new Date(d + "T00:00:00"); return long ? `${t.getMonth() + 1}月${t.getDate()}日（${WD[t.getDay()]}）` : `${t.getMonth() + 1}/${t.getDate()}（${WD[t.getDay()]}）`; };

  const S = { index: null, stats: null, cache: {}, route: null, prev: null, clicked: null, scroll: {},
    type: store.get("type", "balance"), liveOnly: store.get("liveOnly", "1") === "1", sort: store.get("sort", "time"),
    budget: +store.get("budget", 3000), perRace: +store.get("perRace", 1000), planType: store.get("planType", "auto") };
  const TONE = { gensen: "#0f8f8f", kaishu: "#b0780a", tekichu: "#2f7d32", nisha: "#1c9a4b", balance: "#8a4fd3", chuana: "#d98a00", oana: "#d14a9c" };
  const GLYPH = {
    gensen: '<circle cx="20" cy="20" r="10" fill="none" stroke="#fff" stroke-width="3"/><circle cx="20" cy="20" r="3.5" fill="#fff"/><path d="M20 5v6M20 29v6M5 20h6M29 20h6" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>',
    kaishu: '<path d="M13 10l7 10 7-10M20 20v11M13 21h14M13 26h14" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
    tekichu: '<path d="M10 21l7 7 13-15" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>',
    nisha: '<circle cx="14" cy="20" r="6" fill="none" stroke="#fff" stroke-width="3"/><path d="M22 20h10M28 15l5 5-5 5" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
    balance: '<path d="M20 9v22M10 14h20M10 14l-4 9h8zM30 14l-4 9h8zM14 31h12" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>',
    chuana: '<polygon points="20,8 31,18 20,32 9,18" fill="none" stroke="#fff" stroke-width="3" stroke-linejoin="round"/><path d="M9 18h22" stroke="#fff" stroke-width="2"/>',
    oana: '<polygon points="20,7 23.5,16 33,16.5 25.5,22.5 28,32 20,26.5 12,32 14.5,22.5 7,16.5 16.5,16" fill="#fff"/>' };
  const avatar = (id, size = 40) => `<svg class="av" width="${size}" height="${size}" viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="20" fill="${TONE[id] || "#5a6a7b"}"/>${GLYPH[id] || ""}</svg>`;

  async function getJSON(p) { const r = await fetch(p, { cache: "no-cache" }); if (!r.ok) throw new Error(p); return r.json(); }
  async function loadDay(d) { if (!S.cache[d]) S.cache[d] = await getJSON(`data/pred/${d}.json`); return S.cache[d]; }

  // ---- ルーティング（URLに状態を持たせ、ブラウザの戻る・進む・新しいタブで開くに対応） ----
  const H = {
    home: () => "#/home",
    yoso: (date, stadium = "all", type = S.type) => `#/yoso/${date}/${stadium}/${type}`,
    race: (date, jcd, rno) => `#/race/${date}/${jcd}/${rno}`,
    races: (date, stadium = "all") => `#/races/${date}/${stadium}`,
    yosan: (date) => `#/yosan/${date}`,
    seiseki: (p = store.get("period", "30")) => `#/seiseki/${p}`,
    kaisetsu: () => "#/kaisetsu" };
  function parse(hash) {
    const p = hash.replace(/^#\/?/, "").split("/").filter(Boolean), L = S.index.latest, okd = (d) => (S.index.dates.includes(d) ? d : L);
    switch (p[0]) {
      case "yoso": return { name: "yoso", date: okd(p[1]), stadium: p[2] && p[2] !== "all" ? p[2] : "all", type: strat(p[3]) ? p[3] : (strat(S.type) ? S.type : S.stats.strategies[0].id) };
      case "race": return { name: "race", date: okd(p[1]), jcd: p[2], rno: +p[3] };
      case "races": return { name: "races", date: okd(p[1]), stadium: p[2] && p[2] !== "all" ? p[2] : "all" };
      case "yosan": return { name: "yosan", date: okd(p[1]) };
      case "seiseki": return { name: "seiseki", period: ["7", "30", "all", "live"].includes(p[1]) ? p[1] : "30" };
      case "kaisetsu": return { name: "kaisetsu" };
      default: return { name: "home" };
    }
  }

  // ---- 時刻（日本時間） ----
  function jstNow() { const n = new Date(); return new Date(n.getTime() + (n.getTimezoneOffset() + 540) * 60000); }
  function todayJST() { const j = jstNow(); return `${j.getFullYear()}-${String(j.getMonth() + 1).padStart(2, "0")}-${String(j.getDate()).padStart(2, "0")}`; }
  function minsLeft(date, race) {
    const t = todayJST(); if (date < t) return -9999; if (date > t) return 9999;
    const j = jstNow(), [h, m] = race.start.split(":").map(Number); return h * 60 + m - 2 - (j.getHours() * 60 + j.getMinutes());
  }
  const isOpen = (date, race) => !race.result && minsLeft(date, race) > 0;
  function status(date, race) {
    if (race.result) return `<span class="st done">確定</span>`;
    const m = minsLeft(date, race);
    if (m <= 0) return `<span class="st wait">${m === -9999 ? "結果なし" : "締切・結果待ち"}</span>`;
    if (m === 9999) return `<span class="st open">発売前</span>`;
    return `<span class="st ${m <= 20 ? "soon" : "open"}">締切まで${m >= 60 ? Math.floor(m / 60) + "時間" + (m % 60) + "分" : m + "分"}</span>`;
  }

  // ---- 部品 ----
  let FR = {};   // 表示中レースの 車番→色（競輪は車番ごとに色が決まっている）
  const setFR = (race) => { FR = {}; for (const h of race.horses) FR[h.num] = h.frame; };
  const ln = (n) => `<span class="ln b${FR[n] || 0}">${n}</span>`;
  const combo = (c, kind) => String(c).split("-").map(ln).join(`<i>${kind === "tierce" ? "→" : "-"}</i>`);
  const oddsTxt = (o) => (o >= 100 ? Math.round(o) : o.toFixed(1)) + "倍";
  function ticket(p, won, showOdds = true, kind) {
    const c = typeof p === "string" ? p : p.c;
    return `<span class="tk${won ? " won" : ""}${p.m === 0 ? " sub" : ""}" title="${p.p ? `AI確率 ${pct(p.p, 1)}・期待値 ${(p.p * p.o).toFixed(2)}${p.m === 0 ? "（押さえ）" : ""}` : ""}">${combo(c, kind)}${showOdds && p.o ? `<i class="od num">${oddsTxt(p.o)}</i>` : ""}</span>`;
  }
  const strat = (id) => S.stats.strategies.find((s) => s.id === id);
  const hitOf = (race, sid) => (race.result && race.result.hits && race.result.hits[sid]) || null;
  const allRaces = (day) => day.venues.flatMap((st) => st.races.map((r) => [st, r]));
  const favOf = (race) => race.horses.find((h) => h.num === race.fav) || race.horses[0];
  const hasOdds = () => true;   // 競輪版は推定オッズで買い目を出すので、常に買い目あり
  const whyS = (race, sid) => { const w = (race.why || {})[sid]; return !w ? "" : typeof w === "string" ? w : w.s; };
  const whyD = (race, sid) => { const w = (race.why || {})[sid]; return !w ? "" : typeof w === "string" ? w : w.d; };
  function picksHTML(race, sid) {
    setFR(race);
    const p = race.picks[sid], kind = (strat(sid) || {}).kind;
    if (!hasOdds(race) && !race.result) return `<span class="pending">オッズ発表後に買い目を表示</span>`;
    if (!p || !p.length) return `<span class="nopick">見送り</span>`;
    const h = hitOf(race, sid);
    return p.map((x, i) => (x.m === 0 && (i === 0 || p[i - 1].m !== 0) ? `<span class="lbl">押さえ</span>` : "") + ticket(x, h && h.combo.includes(x.c), true, kind)).join("");
  }
  const bars = (race) => { const hs = race.horses.slice().sort((a, b) => b.win - a.win);
    return `<div class="bars" aria-label="1着確率（高い順）">${hs.map((b) => `<span class="b${b.frame}" style="flex:${Math.max(b.win, 0.01)}" title="${b.num}番 ${esc(b.name)} 1着確率 ${pct(b.win)}">${b.win >= 0.09 ? b.num : ""}</span>`).join("")}</div>`; };

  // ---- 成績の集計（stats.daily から期間を切り出す） ----
  function agg(sid, from, to) {
    const d = S.stats.daily, q = d.rows[sid], o = { races: 0, bets: 0, hits: 0, ret: 0 };
    if (q) d.dates.forEach((dt, i) => { if (dt >= from && (!to || dt <= to)) { o.races += q.races[i]; o.bets += q.bets[i]; o.hits += q.hits[i]; o.ret += q.ret[i]; } });
    o.roi = o.bets ? o.ret / (o.bets * 100) : 0; o.hit_rate = o.races ? o.hits / o.races : 0; o.avg_pay = o.hits ? o.ret / o.hits : 0;
    return o;
  }
  function periodFrom(p) { const d = S.stats.daily.dates; return p === "all" ? d[0] : p === "live" ? S.stats.launch_date : d[Math.max(0, d.length - +p)]; }
  const PNAME = { 7: "直近7日", 30: "直近30日", all: "全期間", live: "公開後" };
  function ranking(p) { const from = periodFrom(p); return S.stats.strategies.map((s) => ({ s, r: agg(s.id, from) })).sort((a, b) => (b.r.bets > 0) - (a.r.bets > 0) || b.r.roi - a.r.roi); }
  function recommended() {
    const from = periodFrom("30"), cnt = {};
    for (const [, r] of allRaces(S.today)) for (const sid in r.picks) if (r.picks[sid].length) cnt[sid] = (cnt[sid] || 0) + 1;
    const anyPicks = Object.keys(cnt).length > 0;
    const list = S.stats.strategies.map((s) => { const r = agg(s.id, from); return { s, r, n: cnt[s.id] || 0, score: (r.ret + 20000 * 0.8) / (r.bets * 100 + 20000) }; });
    const ok = list.filter((x) => (x.n >= 1 || !anyPicks) && x.r.races >= 20);
    return { best: (ok.length ? ok : list).slice().sort((a, b) => b.score - a.score)[0], list };
  }

  // ================= ホーム =================
  function mini(date, st, r, note) {
    return `<a class="mini" href="${H.race(date, st.code, r.rno)}"><span class="rno num">${r.rno}R</span><span class="mm"><b>${esc(st.name)}</b> <span class="num">${r.start}</span> ${status(date, r)}<br><span class="muted">${note}</span></span><span class="conf ${r.conf}">${r.conf}</span></a>`;
  }
  function renderHome(main) {
    const day = S.today, date = S.index.latest, isToday = date === todayJST();
    const races = allRaces(day), open = races.filter(([, r]) => isOpen(date, r)), done = races.filter(([, r]) => r.result);
    const next = open.slice().sort((a, b) => a[1].start.localeCompare(b[1].start))[0];
    const rec = recommended(), b = rec.best;
    const pool = open.length ? open : races, pm = (r) => favOf(r).win;
    const bestEV = (r) => { let m = null; for (const sid in r.picks) { const s = strat(sid); if (!s || s.live) continue; for (const p of r.picks[sid]) if (p.p >= 0.03 && (!m || p.p * p.o > m.ev)) m = { ev: p.p * p.o, p, sid }; } return m; };
    const groups = [
      ["堅いレース", "本命選手の1着確率が高い順", pool.slice().sort((a, c) => pm(c[1]) - pm(a[1])).slice(0, 4).map(([st, r]) => mini(date, st, r, `${r.fav}番 ${esc(favOf(r).name)} ${pct(pm(r))}`))],
      ["波乱含みのレース", "本命選手の1着確率が低い順", pool.slice().sort((a, c) => pm(a[1]) - pm(c[1])).slice(0, 4).map(([st, r]) => mini(date, st, r, `本命でも${pct(pm(r))}`))],
      ["期待値の高い買い目", "AI確率×推定オッズ（確率3%以上）", pool.map(([st, r]) => [st, r, bestEV(r)]).filter((x) => x[2]).sort((a, c) => c[2].ev - a[2].ev).slice(0, 4).map(([st, r, m]) => mini(date, st, r, `${m.p.c}　期待値${m.ev.toFixed(2)}（${esc(strat(m.sid).name)}）`))]];
    const hits = [];
    for (const [st, r] of done) for (const sid in r.result.hits) if (strat(sid)) hits.push({ st, r, sid, h: r.result.hits[sid] });
    hits.sort((a, c) => c.h.pay - a.h.pay);
    main.appendChild(el(`<div class="grid home"><div class="stack">
      <section class="hero"><div><div class="k">${dlabel(date, true)} ${isToday ? "本日" : date > todayJST() ? "次回" : "直近"}の開催</div>
        <div class="big num">${day.venues.length}<small>場</small>${races.length}<small>レース</small></div></div>
        <div class="heroR"><div class="k">${next ? "次の発走" : "結果確定"}</div><div class="v">${next ? `<a href="${H.race(date, next[0].code, next[1].rno)}">${esc(next[0].name)} ${next[1].rno}R <span class="num">${next[1].start}</span></a>` : `<span class="num">${done.length}/${races.length}</span>R`}</div>${next ? status(date, next[1]) : ""}</div></section>
      <section class="card"><div class="eyebrow">本日のおすすめ予想師</div>
        <div class="recmain">${avatar(b.s.id, 64)}<div><h2>${esc(b.s.who)}</h2><div class="muted">${esc(b.s.name)}（${b.s.label}）・${esc(b.s.tagline)}</div></div>
          <div class="kpis" style="margin-left:auto"><div><div class="k">直近30日 回収率</div><div class="v num${b.r.roi >= 1 ? " good" : ""}">${b.r.bets ? pct(b.r.roi) : "-"}</div></div>
          <div><div class="k">的中率</div><div class="v num">${b.r.races ? pct(b.r.hit_rate, 1) : "-"}</div></div>
          <div><div class="k">本日の対象</div><div class="v num">${b.n}<small>R</small></div></div></div></div>
        <p class="why" style="margin-top:10px">${b.r.races >= 20 ? `直近30日（${yen(b.r.races)}レース購入）の回収率が、本日対象レースのある予想師の中で最も高いため選びました。` : "実績がまだ少ないため、検証期間の成績をもとに選びました。"}${esc(b.s.aim || "")}。${b.r.roi < 1 ? "回収率は100%未満なので、少額で楽しむ前提でどうぞ。" : ""}</p>
        <div class="btns"><a class="btn" href="${H.yoso(date, "all", b.s.id)}">買い目を見る</a><a class="btn ghost" href="${H.yosan(date)}" data-plan="${b.s.id}">この予想師で予算プラン</a></div>
        <div class="others">${rec.list.filter((x) => x.s.id !== b.s.id).map((x) => `<a class="oth" href="${H.yoso(date, "all", x.s.id)}">${avatar(x.s.id, 30)}<span><b>${esc(x.s.who)}</b><br><span class="muted">${esc(x.s.name)}・<span class="num">${x.r.bets ? pct(x.r.roi) : "集計中"}</span>・本日${x.n}R</span></span></a>`).join("")}</div></section>
      <section class="card"><h2>注目レース</h2><p class="sub">${open.length ? "これから発売のレースから" : "本日の全レースから"}</p>
        <div class="cols3">${groups.map(([t, sub, items]) => `<div><h3 style="margin-top:0">${t}<small>${sub}</small></h3><div class="minis">${items.join("") || `<span class="muted">該当なし</span>`}</div></div>`).join("")}</div></section>
    </div><div class="stack">
      <section class="card"><h2>的中速報</h2><p class="sub">${done.length}レース確定・的中${hits.length}件（払戻の大きい順）</p>
        <div class="hits">${hits.length ? hits.slice(0, 8).map((x) => `<a class="hitrow" href="${H.race(date, x.st.code, x.r.rno)}">${avatar(x.sid, 26)}<span class="mm"><b>${esc(x.st.name)} ${x.r.rno}R</b> ${esc(strat(x.sid).who)}<br><span class="tk won">${(setFR(x.r), combo(x.h.combo[0], strat(x.sid).kind))}</span></span><span class="pay num">${yen(x.h.pay)}円</span></a>`).join("") : `<span class="muted">${done.length ? "まだ的中がありません。" : "結果が出ると、ここに的中した予想が並びます。"}</span>`}</div></section>
      ${rankCard("30", true)}
    </div></div>`));
    main.querySelectorAll("[data-plan]").forEach((a) => a.addEventListener("click", () => { S.planType = a.dataset.plan; store.set("planType", S.planType); }));
  }

  // ================= 予想一覧 =================
  function sidebar(R, day, forPlan) {
    const ds = S.index.dates, i = ds.indexOf(R.date), to = (d) => (forPlan ? H.yosan(d) : H.yoso(d, "all", R.type));
    const from = periodFrom("30");
    return `<aside class="card side">
      <div><h4>開催日</h4><div class="datenav"><a href="${i < ds.length - 1 ? to(ds[i + 1]) : "#"}" aria-disabled="${i >= ds.length - 1}" title="前の日" aria-label="前の日">‹</a>
        <select id="datesel" aria-label="開催日">${ds.map((d) => `<option value="${d}" ${d === R.date ? "selected" : ""}>${dlabel(d)}${d === S.index.latest ? " 最新" : ""}</option>`).join("")}</select>
        <a href="${i > 0 ? to(ds[i - 1]) : "#"}" aria-disabled="${i <= 0}" title="次の日" aria-label="次の日">›</a></div></div>
      ${forPlan ? "" : `<div><h4>予想タイプ</h4><div class="typelist">${S.stats.strategies.map((s) => { const r = agg(s.id, from); return `<a href="${H.yoso(R.date, R.stadium, s.id)}" aria-current="${s.id === R.type}" data-keep>${avatar(s.id, 26)}<span>${esc(s.name)}<small>${esc(s.who)}・${s.label}</small></span><span class="r num${r.roi >= 1 ? " good" : ""}" title="直近30日の回収率">${r.bets ? pct(r.roi) : "-"}</span></a>`; }).join("")}</div></div>
      <div><h4>競輪場</h4><div class="stadlist"><a class="chip all" href="${H.yoso(R.date, "all", R.type)}" aria-current="${R.stadium === "all"}" data-keep>全場</a>${day.venues.map((st) => `<a class="chip" href="${H.yoso(R.date, st.code, R.type)}" aria-current="${R.stadium === st.code}" data-keep>${esc(st.name)}</a>`).join("")}</div></div>
      <div><h4>表示</h4><label class="toggle"><input type="checkbox" id="liveOnly" ${S.liveOnly ? "checked" : ""}> 発売中のレースだけ</label>
        <select class="sort" id="sort" aria-label="並び順" style="margin-top:8px"><option value="time" ${S.sort === "time" ? "selected" : ""}>発走の早い順</option><option value="conf" ${S.sort === "conf" ? "selected" : ""}>信頼度の高い順</option><option value="ev" ${S.sort === "ev" ? "selected" : ""}>期待値の高い順</option></select></div>`}
    </aside>`;
  }
  function bindSidebar(root, R, forPlan) {
    const sel = root.querySelector("#datesel"); if (sel) sel.addEventListener("change", () => { location.hash = forPlan ? H.yosan(sel.value) : H.yoso(sel.value, "all", R.type); });
    const lo = root.querySelector("#liveOnly"); if (lo) lo.addEventListener("change", () => { S.liveOnly = lo.checked; store.set("liveOnly", S.liveOnly ? "1" : "0"); render(true); });
    const so = root.querySelector("#sort"); if (so) so.addEventListener("change", () => { S.sort = so.value; store.set("sort", S.sort); render(true); });
  }
  function daySummary(R, day) {
    let races = 0, bets = 0, ret = 0, hits = 0;
    for (const [st, r] of allRaces(day)) {
      if (R.stadium !== "all" && st.code !== R.stadium) continue;
      const c = r.result?.cost?.[R.type] ?? 0; if (!c) continue;
      races++; bets += c; const h = hitOf(r, R.type); if (h) { hits++; ret += h.pay; }
    }
    if (!races) return "";
    const roi = ret / (bets * 100), pl = ret - bets * 100;
    return `<section class="card summary"><div><div class="k">この日の購入（確定分）</div><div class="v num">${races}R / ${bets}点</div></div>
      <div><div class="k">的中</div><div class="v num">${hits}R (${pct(hits / races)})</div></div>
      <div><div class="k">回収率</div><div class="v num${roi >= 1 ? " good" : ""}">${pct(roi)}</div></div>
      <div><div class="k">収支（各100円）</div><div class="v num${pl >= 0 ? " good" : ""}">${pl >= 0 ? "+" : ""}${yen(pl)}円</div></div></section>`;
  }
  function raceRow(R, st, race) {
    const sid = R.type, h = hitOf(race, sid), res = race.result, f = favOf(race), kind = strat(sid).kind;
    setFR(race);
    const right = res ? `<span class="tk">${combo(res.order.join("-"), "tierce")}</span><br>${h ? `<span class="tag">的中 ${yen(h.pay)}円</span>` : (race.picks[sid] || []).length ? `<span class="muted">不的中</span>` : `<span class="muted">確定</span>`}` : `<span class="conf ${race.conf}" title="AI信頼度（本命選手の1着確率）">${race.conf}</span><br>${status(R.date, race)}`;
    return `<a class="row${h ? " hit" : ""}" href="${H.race(R.date, st.code, race.rno)}" title="クリックで出走表と全予想師の買い目・理由を表示">
      <div class="rno num">${race.rno}R<small>${esc(race.start)}</small></div>
      <div class="meta"><b>${esc(st.name)} ${esc(race.rname)}</b>${race.grade ? `<span class="grade">${esc(race.grade)}</span>` : ""}<br>${race.n}車立て　本命 ${ln(f.num)} ${esc(f.name)} <span class="num">${pct(f.win)}</span></div>
      ${bars(race)}
      <div class="picks">${picksHTML(race, sid)}</div>
      <div class="rowR">${right}</div>
      <p class="why">${esc(hasOdds(race) || res ? whyS(race, sid) : race.summary || "")}</p></a>`;
  }
  function renderYoso(main, R, day) {
    const s = strat(R.type), r30 = agg(R.type, periodFrom("30")), lg = S.stats.backtest.long?.rows?.[R.type];
    const anyOpen = allRaces(day).some(([, r]) => isOpen(R.date, r));
    const noOdds = !allRaces(day).some(([, r]) => hasOdds(r) || r.result);
    let list = allRaces(day).filter(([st, r]) => (R.stadium === "all" ? (noOdds || !hasOdds(r) && !r.result || (r.picks[R.type] || []).length) : st.code === R.stadium) && !(anyOpen && S.liveOnly && !isOpen(R.date, r)));
    const evOf = (r) => { const p = r.picks[R.type] || []; return p.length ? p.reduce((a, x) => a + x.p * x.o, 0) / p.length : -1; };
    if (S.sort === "conf") list.sort((a, b) => favOf(b[1]).win - favOf(a[1]).win);
    else if (S.sort === "ev") list.sort((a, b) => evOf(b[1]) - evOf(a[1]));
    else if (R.stadium === "all") list.sort((a, b) => a[1].start.localeCompare(b[1].start));
    const stName = R.stadium === "all" ? "全場" : day.venues.find((x) => x.code === R.stadium)?.name || "";
    main.appendChild(el(`<div class="grid layout">${sidebar(R, day)}<div class="stack">
      <section class="card typehead">${avatar(R.type, 52)}<div><h2>${esc(s.name)} <span class="muted" style="font-size:13px;font-weight:500">${esc(s.who)}・${s.label}${s.min > 1 ? `・1レース${s.min}点以上` : "・1点勝負"}</span></h2>
        <p class="why" style="max-width:64ch">${esc(s.aim || s.desc)}。オッズは過去の払戻から推定した値です。発走2分前に買い目を固定します。</p></div>
        <div class="kpis"><div><div class="k">直近30日 的中率</div><div class="v num">${r30.races ? pct(r30.hit_rate, 1) : "-"}</div></div>
        <div><div class="k">直近30日 回収率</div><div class="v num${r30.roi >= 1 ? " good" : ""}">${r30.bets ? pct(r30.roi, 1) : "-"}</div></div>
        <div><div class="k">長期検証 回収率</div><div class="v num">${lg ? pct(lg.roi, 1) : "-"}</div></div></div></section>
      ${daySummary(R, day)}
      <div class="pagehead" style="margin:4px 0 0"><h2 style="font-size:16px">${dlabel(R.date, true)} ${esc(stName)}</h2><span class="muted">${list.length}レース${anyOpen && S.liveOnly ? "（発売中のみ）" : ""}</span></div>
      ${list.length ? `<div class="rowhead"><span>レース</span><span>レース名・本命</span><span class="hb">1着確率（高い順）</span><span>買い目（${s.label}）</span><span style="text-align:right">信頼度 / 結果</span></div>
      <div class="rows">${list.map(([st, r]) => raceRow(R, st, r)).join("")}</div>` : `<p class="empty">条件に合う「${esc(s.name)}」のレースがありません。左の「発売中のレースだけ」を外すと終了分も表示されます。</p>`}
    </div></div>`));
    bindSidebar(main, R);
  }

  // ================= レース一覧（全レース） =================
  function allRow(R, st, race) {
    const res = race.result; setFR(race); const f = favOf(race);
    const tips = S.stats.strategies.map((s) => { const n = (race.picks[s.id] || []).length, h = hitOf(race, s.id);
      return `<span class="tipc${n ? "" : " off"}${h ? " won" : ""}" title="${esc(s.name)}：${n ? n + "点" + (h ? "（的中）" : "") : "見送り"}">${avatar(s.id, 20)}<b class="num">${n || "-"}</b></span>`; }).join("");
    return `<a class="row${Object.keys((res || {}).hits || {}).length ? " hit" : ""}" href="${H.race(R.date, st.code, race.rno)}" title="クリックで出走表・AIの見立て・全予想師の買い目と理由を表示">
      <div class="rno num">${race.rno}R<small>${esc(race.start)}</small></div>
      <div class="meta"><b>${esc(st.name)} ${esc(race.rname)}</b>${race.grade ? `<span class="grade">${esc(race.grade)}</span>` : ""}<br>${race.n}車立て　本命 ${ln(f.num)} ${esc(f.name)} <span class="num">${pct(f.win)}</span></div>
      ${bars(race)}
      <div class="picks tips1">${tips}</div>
      <div class="rowR">${res ? `<span class="tk">${combo(res.order.join("-"), "tierce")}</span><br><span class="muted">確定</span>` : `<span class="conf ${race.conf}" title="AI信頼度（本命選手の1着確率）">${race.conf}</span><br>${status(R.date, race)}`}</div>
      <p class="why">${esc(race.summary || "")}</p></a>`;
  }
  function renderRaces(main, R, day) {
    const ds = S.index.dates, i = ds.indexOf(R.date);
    let list = allRaces(day).filter(([st]) => R.stadium === "all" || st.code === R.stadium);
    if (R.stadium === "all") list.sort((a, b) => a[1].start.localeCompare(b[1].start) || a[0].code - b[0].code);
    const done = list.filter(([, r]) => r.result).length;
    main.appendChild(el(`<div class="stack">
      <div class="pagehead" style="margin:0"><h2>レース一覧</h2>
        <div class="datenav" style="min-width:230px"><a href="${i < ds.length - 1 ? H.races(ds[i + 1]) : "#"}" aria-disabled="${i >= ds.length - 1}" title="前の日" aria-label="前の日">‹</a>
          <select id="datesel" aria-label="開催日">${ds.map((d) => `<option value="${d}" ${d === R.date ? "selected" : ""}>${dlabel(d)}${d === S.index.latest ? " 最新" : ""}</option>`).join("")}</select>
          <a href="${i > 0 ? H.races(ds[i - 1]) : "#"}" aria-disabled="${i <= 0}" title="次の日" aria-label="次の日">›</a></div>
        <span class="muted">${list.length}レース・確定${done}</span></div>
      <div class="picks"><a class="chip" href="${H.races(R.date)}" aria-current="${R.stadium === "all"}" data-keep>全場（時刻順）</a>${day.venues.map((st) => `<a class="chip" href="${H.races(R.date, st.code)}" aria-current="${R.stadium === st.code}" data-keep>${esc(st.name)}</a>`).join("")}</div>
      <p class="sub" style="margin:0">おすすめかどうかに関係なく、すべてのレースを表示しています。行をクリックすると、出走表・AIの見立て・全予想師の買い目と理由（見送りの理由も）を確認できます。右のアイコンは予想師ごとの買い目の点数（「-」は見送り、赤枠は的中）。</p>
      <div class="rowhead"><span>レース</span><span>レース名・本命</span><span class="hb">1着確率</span><span>予想師ごとの点数</span><span style="text-align:right">信頼度 / 結果</span></div>
      <div class="rows">${list.map(([st, r]) => allRow(R, st, r)).join("")}</div></div>`));
    main.querySelector("#datesel").addEventListener("change", (e) => { location.hash = H.races(e.target.value, "all"); });
  }

  // ================= レース詳細 =================
  function renderRace(main, R, day) {
    const st = day.venues.find((x) => x.code === R.jcd), race = st && st.races.find((r) => r.rno === R.rno);
    if (!race) { main.appendChild(el(`<p class="empty">レースが見つかりません。<a class="btn ghost" href="${H.yoso(R.date)}">予想一覧へ</a></p>`)); return; }
    setFR(race);
    const res = race.result, listHref = S.from === "yoso" ? H.yoso(R.date, "all", S.type) : H.races(R.date, st.code), od = hasOdds(race);
    const order = race.horses.slice().sort((a, b) => b.win - a.win).map((h) => h.num);
    const mark = (n) => ["◎", "○", "▲", "△", "△"][order.indexOf(n)] || "";
    const rows = race.horses.map((h) => `<tr><td class="l"><span class="mark">${mark(h.num)}</span>${ln(h.num)}</td><td class="l name"><b>${esc(h.name)}</b> <span class="muted">${esc(h.pref)}（${esc(h.region)}）${h.age ? "・" + h.age + "歳" : ""}</span><br><span class="muted">${esc(h.kyu || "-")}・脚質 ${esc(h.style || "-")}</span></td>
      <td class="num">${pct(h.win, 1)}</td><td class="num">${pct(h.top3)}</td><td class="num">${h.score ? h.score.toFixed(2) : "-"}</td>
      <td class="num">${h.rate == null ? "-" : (h.rate >= 0 ? "+" : "") + h.rate.toFixed(2)}</td><td class="num">${h.runs ? (h.t3 == null ? "-" : pct(h.t3)) : "-"}</td>
      <td class="num">${h.wr == null ? "-" : h.wr + "%"}</td><td class="num">${h.ln_size}</td><td class="num">${h.days == null ? "-" : h.days >= 200 ? "200+" : h.days}</td>${res ? `<td class="num"><b>${h.place || "-"}</b></td>` : ""}</tr>`).join("");
    const cm = race.comment, cmHTML = `<dl class="comment">${cm.map(([t, s]) => `<dt>${esc(t)}</dt><dd>${esc(s)}</dd>`).join("")}</dl>`;
    const KN = { tierce: "3連単", umatan: "2車単" };
    const tops = race.top ? Object.keys(KN).filter((k) => race.top[k]).map((k) => `<h3>${KN[k]} 確率上位</h3><div class="tblwrap"><table><thead><tr><th class="l">組</th><th>AI確率</th><th>推定オッズ</th><th>期待値</th></tr></thead><tbody>${race.top[k].map((t) => `<tr><td class="l"><span class="tk">${combo(t.c, k)}</span></td><td class="num">${pct(t.p, 1)}</td><td class="num">${oddsTxt(t.o)}</td><td class="num">${(t.p * t.o).toFixed(2)}</td></tr>`).join("")}</tbody></table></div>`).join("") : "";
    const tips = S.stats.strategies.slice().sort((a, b) => ((race.picks[b.id] || []).length > 0) - ((race.picks[a.id] || []).length > 0)).map((s) => {
      const p = race.picks[s.id] || [], h = hitOf(race, s.id);
      const state = !od && !res ? `<span class="pending">オッズ待ち</span>` : !p.length ? `<span class="muted">見送り</span>` : res ? (h ? `<span class="tag">的中 払戻${yen(h.pay)}円</span>` : `<span class="muted">不的中</span>`) : `<b class="num">${p.length}</b>点`;
      const tb = p.length ? `<div class="tblwrap"><table><thead><tr><th class="l">買い目</th><th class="l">区分</th><th>AI確率</th><th>推定オッズ</th><th>期待値</th></tr></thead><tbody>${p.map((x) => `<tr><td class="l">${ticket(x, h && h.combo.includes(x.c), false, s.kind)}</td><td class="l"><span class="kind${x.m === 0 ? "" : " core"}">${x.m === 0 ? "押さえ" : "本線"}</span></td><td class="num">${pct(x.p, 1)}</td><td class="num">${oddsTxt(x.o)}</td><td class="num">${(x.p * x.o).toFixed(2)}</td></tr>`).join("")}</tbody></table></div>` : "";
      return `<section class="card tip${s.id === S.type ? " cur" : ""}${h ? " hit" : ""}"><div class="tiphead">${avatar(s.id, 36)}<div><b>${esc(s.who)}</b><br><span class="muted" style="font-size:12px">${esc(s.name)}・${s.label}</span></div><div class="r">${state}</div></div>${tb}<p>${esc(od || res ? whyD(race, s.id) : (s.aim || s.desc) + "。")}</p></section>`;
    }).join("");
    const idx = st.races.indexOf(race), prev = st.races[idx - 1], next = st.races[idx + 1];
    const payRows = res ? ["umatan", "tierce"].filter((k) => res.pay[k]).map((k) => `<tr><td class="l">${{ umatan: "2車単", tierce: "3連単" }[k]}</td><td class="l"><span class="picks">${res.pay[k].map(([c]) => `<span class="tk">${combo(c, k)}</span>`).join("")}</span></td><td class="num">${res.pay[k].map(([, y]) => yen(y) + "円").join(" / ")}</td></tr>`).join("") : "";
    main.appendChild(el(`<div>
      <div class="crumbs"><a class="back" id="back" href="${listHref}">← 一覧に戻る</a>
        ${prev ? `<a class="chip" href="${H.race(R.date, st.code, prev.rno)}">‹ ${prev.rno}R</a>` : ""}${next ? `<a class="chip" href="${H.race(R.date, st.code, next.rno)}">${next.rno}R ›</a>` : ""}</div>
      <div class="pagehead"><h2>${esc(st.name)} <span class="num">${race.rno}R</span> ${esc(race.rname)}${race.grade ? `<span class="grade">${esc(race.grade)}</span>` : ""}</h2><span>${dlabel(R.date, true)} 発走 <b class="num">${race.start}</b>・${esc(race.cond)}・${race.n}車立て</span>${status(R.date, race)}<span class="conf ${race.conf}" title="AI信頼度">信頼度 ${race.conf}</span></div>
        <section class="card" style="margin-bottom:16px"><h2>出走表とAIの評価</h2><p class="sub">◎○▲△は1着確率の高い順。レーティング＝過去の結果から計算した、相手の強さも加味した強さ（0が平均）。直近3連対率＝最近のレースほど重く数えた3着以内の率。勝率＝KEIRIN.JPの直近4か月の勝率。同地区＝同じ地区の選手の数（ラインの推定に使用）。</p>
          <div class="tblwrap"><table><thead><tr><th class="l">車番</th><th class="l">選手・府県（地区）/ 級班・脚質</th><th>AI 1着</th><th>AI 3着内</th><th>競走得点</th><th>レーティング</th><th>直近3連対率</th><th>勝率</th><th>同地区</th><th>間隔(日)</th>${res ? "<th>着順</th>" : ""}</tr></thead><tbody>${rows}</tbody></table></div>
          <div style="margin-top:12px">${bars(race)}</div></section>
      <div class="grid racegrid"><div class="stack">
        <section class="card"><h2>AIの見立て</h2><p class="sub">過去の成績から計算した確率にもとづく自動コメントです。</p>${cmHTML}</section>
      </div><div class="stack">
        ${res ? `<section class="card"><h2>結果</h2><div class="resultbox"><span class="tk won" style="font-size:16px">${combo(res.order.join("-"), "tierce")}</span></div><div class="tblwrap" style="margin-top:8px"><table><tbody>${payRows}</tbody></table></div></section>` : ""}
        ${tops ? `<section class="card"><h2>組み合わせの確率</h2><p class="sub">推定オッズは過去の払戻から推定した値。期待値＝確率×オッズ（1.0で損益トントン）。</p>${tops}</section>` : `<section class="card"><h2>組み合わせの確率</h2><p class="sub">確率上位の組み合わせを準備中です。</p></section>`}
      </div></div>
      <div class="pagehead" style="margin-top:22px"><h2 style="font-size:17px">予想師ごとの買い目と理由</h2><span class="muted">オッズは推定値。購入前に実際のオッズを確認してください</span></div>
      <div class="tips">${tips}</div></div>`));
    main.querySelector("#back").addEventListener("click", (e) => { if (S.prev && S.prev.name !== "race") { e.preventDefault(); S.clicked = null; history.back(); } });
  }

  // ================= 予算プラン =================
  function buildPlan(date, day, sid, budget, perRace, onlyOpen) {
    const need = Math.max(1, strat(sid).min || 1), cands = [];
    for (const [st, r] of allRaces(day)) {
      const p = r.picks[sid] || []; if (!p.length || (onlyOpen && !isOpen(date, r))) continue;
      cands.push({ st, r, ev: p.reduce((a, x) => a + x.p * x.o, 0) / p.length });
    }
    cands.sort((a, b) => b.ev - a.ev);
    // 1レースに寄せすぎないよう最大6レース程度に分散。ただしそのタイプの最低点数ぶんは確保し、上限は超えない
    const base = Math.min(perRace, Math.max(need * 100, Math.floor(budget / Math.min(6, Math.max(1, cands.length)) / 100) * 100));
    let left = budget; const plan = [];
    for (const c of cands) {
      const b = Math.floor(Math.min(base, left) / 100) * 100; if (b < 100) break;
      const tk = c.r.picks[sid].slice().sort((x, y) => (y.m ?? 1) - (x.m ?? 1) || y.p * y.o - x.p * x.o).slice(0, b / 100);
      const w = tk.map((x) => 1 / Math.max(x.o, 1)), ws = w.reduce((a, x) => a + x, 0);
      const stakes = tk.map((x, i) => Math.max(100, Math.round((b * w[i]) / ws / 100) * 100));
      let sum = stakes.reduce((a, x) => a + x, 0);
      while (sum > b) { const i = stakes.indexOf(Math.max(...stakes)); stakes[i] -= 100; sum -= 100; }
      left -= sum; plan.push({ ...c, bets: tk.map((x, i) => ({ ...x, stake: stakes[i] })), sum });
    }
    return plan.sort((a, b) => a.r.start.localeCompare(b.r.start));
  }
  function renderYosan(main, R, day) {
    const rec = recommended().best.s.id, sid = S.planType === "auto" || !strat(S.planType) ? rec : S.planType, s = strat(sid);
    const anyOpen = allRaces(day).some(([, r]) => isOpen(R.date, r));
    const plan = buildPlan(R.date, day, sid, S.budget, S.perRace, anyOpen);
    const total = plan.reduce((a, x) => a + x.sum, 0), nb = plan.reduce((a, x) => a + x.bets.length, 0);
    const exp = plan.reduce((a, x) => a + x.bets.reduce((q, t) => q + t.stake * t.p * t.o, 0), 0);
    const pAny = 1 - plan.reduce((a, x) => a * (1 - Math.min(0.99, x.bets.reduce((q, t) => q + t.p, 0))), 1);
    const settled = plan.filter((x) => x.r.result), spent = settled.reduce((a, x) => a + x.sum, 0);
    const back = settled.reduce((a, x) => { const h = hitOf(x.r, sid), pay = (x.r.result.pay || {})[s.kind] || []; return a + (h ? x.bets.reduce((q, t) => { const w = pay.find(([c]) => c === t.c); return q + (w ? (t.stake / 100) * w[1] : 0); }, 0) : 0); }, 0);
    const od = s.kind === "win" ? "実オッズ" : "推定オッズ";
    const summary = !plan.length ? "" : `<section class="card"><h2>プランの概要</h2>
      <div class="kpis" style="margin:8px 0"><div><div class="k">購入額</div><div class="v num">${yen(total)}円</div></div><div><div class="k">レース / 点数</div><div class="v num">${plan.length}R / ${nb}点</div></div>
      <div><div class="k">1つ以上当たる確率</div><div class="v num">${pct(pAny)}</div></div><div><div class="k">期待回収率</div><div class="v num${exp / total >= 1 ? " good" : ""}">${pct(exp / total, 1)}</div></div></div>
      ${settled.length ? `<p style="margin:0 0 8px">実際の結果（${settled.length}R確定）：払戻 <b class="num${back - spent >= 0 ? " good" : ""}">${yen(back)}円</b>・収支 <b class="num${back - spent >= 0 ? " good" : ""}">${back - spent >= 0 ? "+" : ""}${yen(back - spent)}円</b></p>` : ""}
      <p class="why">${avatar(sid, 18)} <b>配分の考え方</b>：${esc(s.who)}（${esc(s.name)}）の買い目がある${anyOpen ? "発売中の" : ""}レースを、期待値（AI確率×${od}）の平均が高い順に並べ、上から${plan.length}レースを選びました。1レースあたりは最大${yen(Math.max(...plan.map((x) => x.sum)))}円。同じレースの中では、どの買い目が当たっても払戻がほぼ同じになるよう、オッズの低い買い目ほど厚く張っています（本線を優先）。</p>
      <p class="why" style="margin-top:6px">${exp / total < 1 ? `期待回収率は${pct(exp / total, 1)}で100%未満です。続けるほど減る計算なので、余裕資金の範囲で。` : "期待回収率は100%を超えていますが、推定値であり保証はありません。"}${total < S.budget - 99 ? `予算のうち${yen(S.budget - total)}円は、条件に合うレースが足りないため残しています。` : ""}${s.min > 1 && S.perRace < s.min * 100 ? `このタイプは1レース${s.min}点以上が基本ですが、上限${yen(S.perRace)}円のため点数を減らしています。` : ""}</p></section>`;
    const cards = plan.map((x) => {
      const h = hitOf(x.r, sid), top = x.bets[0], cover = Math.min(0.99, x.bets.reduce((a, t) => a + t.p, 0));
      const pay = Math.round(x.bets.reduce((a, t) => a + t.stake * t.o, 0) / x.bets.length / 100) * 100;
      return `<section class="card plan${h ? " hit" : ""}"><div class="planhead"><div class="rno num">${x.r.rno}R<small>${x.r.start}</small></div>
        <div class="meta"><a href="${H.race(R.date, x.st.code, x.r.rno)}"><b>${esc(x.st.name)} ${esc(x.r.rname)}</b></a> ${status(R.date, x.r)}<br>計 <b class="num">${yen(x.sum)}円</b>・当たれば約<b class="num">${yen(pay)}円</b></div><span class="conf ${x.r.conf}">${x.r.conf}</span></div>
        <div>${(setFR(x.r), x.bets.map((t) => `<div class="bet${h && h.combo.includes(t.c) ? " won" : ""}">${ticket(t, h && h.combo.includes(t.c), true, s.kind)}<span class="num stake">${yen(t.stake)}円</span></div>`).join(""))}</div>
        <p class="why">信頼度${x.r.conf}。本線${top.c}はAI確率${pct(top.p, 1)}・${od}${oddsTxt(top.o)}（期待値${(top.p * top.o).toFixed(2)}）。${x.bets.length}点で的中見込み${pct(cover)}、このレースの期待回収率は約${pct(x.bets.reduce((a, t) => a + t.stake * t.p * t.o, 0) / x.sum)}。${esc(x.r.summary || "")}</p>
        ${x.r.result ? `<div class="picks"><span class="lbl">結果</span><span class="tk">${combo(x.r.result.order.join("-"), "tierce")}</span>${h ? `<span class="tag">的中 ${yen(h.pay)}円（100円あたり）</span>` : `<span class="muted">不的中</span>`}</div>` : ""}</section>`;
    }).join("");
    main.appendChild(el(`<div class="grid planlayout"><div class="stack">
      <section class="card"><h2>予算プラン</h2><p class="sub">予算を入れると、おすすめのレース・買い目・金額を配分します。</p>
        <div class="fields"><label for="datesel">開催日<span><select id="datesel">${S.index.dates.map((d) => `<option value="${d}" ${d === R.date ? "selected" : ""}>${dlabel(d)}${d === S.index.latest ? " 最新" : ""}</option>`).join("")}</select></span></label>
        <label for="budget">本日の予算<span><input id="budget" type="number" inputmode="numeric" min="100" step="100" value="${S.budget}"> 円</span></label>
        <label for="perRace">1レースの上限<span><input id="perRace" type="number" inputmode="numeric" min="100" step="100" value="${S.perRace}"> 円</span></label>
        <label for="planType">予想師<span><select id="planType"><option value="auto">おまかせ（${esc(strat(rec).who)}）</option>${S.stats.strategies.map((x) => `<option value="${x.id}" ${S.planType === x.id ? "selected" : ""}>${esc(x.who)}・${esc(x.name)}</option>`).join("")}</select></span></label></div>
        <div class="quick">${[1000, 3000, 5000, 10000, 30000].map((v) => `<button class="chip" data-v="${v}" aria-pressed="${S.budget === v}">${yen(v)}円</button>`).join("")}</div></section>
      ${summary}</div>
      <div>${plan.length ? `<div class="pagehead"><h2 style="font-size:16px">${dlabel(R.date, true)} のおすすめ ${plan.length}レース</h2><span class="muted">発走の早い順</span></div><div class="plans">${cards}</div>` : `<p class="empty">${allRaces(day).some(([, r]) => hasOdds(r) || r.result) ? "条件に合うレースがありません。予算か予想師を変えてみてください。" : "条件に合うレースがありません。予算か予想師を変えてみてください。"}</p>`}</div></div>`));
    const upd = () => { S.budget = Math.max(100, +main.querySelector("#budget").value || 0); S.perRace = Math.max(100, +main.querySelector("#perRace").value || 0); S.planType = main.querySelector("#planType").value;
      store.set("budget", S.budget); store.set("perRace", S.perRace); store.set("planType", S.planType); render(true); };
    main.querySelectorAll("#budget,#perRace,#planType").forEach((x) => x.addEventListener("change", upd));
    main.querySelectorAll(".quick .chip").forEach((x) => x.addEventListener("click", () => { main.querySelector("#budget").value = x.dataset.v; upd(); }));
    main.querySelector("#datesel").addEventListener("change", (e) => { location.hash = H.yosan(e.target.value); });
  }

  // ================= 成績 =================
  function rankCard(p, compact) {
    const rk = ranking(p), max = Math.max(1, ...rk.map((x) => x.r.roi));
    const rows = rk.map((x, i) => `<a class="rk" href="${H.yoso(S.index.latest, "all", x.s.id)}" title="${esc(x.s.name)}の買い目を見る"><span class="pos num${i < 3 && x.r.bets ? " top" : ""}">${x.r.bets ? i + 1 : "-"}</span>${avatar(x.s.id, 30)}
      <span class="nm"><b>${esc(x.s.name)}</b> <span class="muted">${esc(x.s.who)}</span><small>${x.s.label}${x.r.bets ? `・的中率${pct(x.r.hit_rate, 1)}・${yen(x.r.races)}R購入・平均配当${yen(x.r.avg_pay)}円` : "・集計中"}</small>
      <span class="bar"><i style="width:${x.r.bets ? Math.min(100, (x.r.roi / max) * 100) : 0}%;background:${TONE[x.s.id]}"></i><em style="left:${Math.min(100, 100 / max)}%"></em></span></span>
      <span class="roi num${x.r.roi >= 1 ? " up" : ""}">${x.r.bets ? pct(x.r.roi, 1) : "-"}</span></a>`).join("");
    return `<section class="card"><h2>回収率ランキング</h2><p class="sub">${PNAME[p]}・各買い目100円で購入した場合。バーの縦線が100%</p><div class="rks">${rows}</div>${compact ? `<div class="btns"><a class="btn ghost" href="${H.seiseki()}">成績をくわしく見る</a></div>` : ""}</section>`;
  }
  function lineChart(p) {
    const d = S.stats.daily, from = periodFrom(p), idx = d.dates.map((x, i) => (x >= from ? i : -1)).filter((i) => i >= 0), labels = idx.map((i) => d.dates[i]);
    const series = S.stats.strategies.map((s) => { let c = 0, g = 0; const q = d.rows[s.id]; return { s, v: idx.map((i) => { if (!q) return null; c += q.bets[i] * 100; g += q.ret[i]; return c >= 20000 ? g / c : null; }) }; }).filter((x) => x.v.some((v) => v != null));
    if (labels.length < 2 || !series.length) return `<p class="muted">期間が短いため、グラフはまだ表示できません。</p>`;
    const W = 680, HH = 300, L = 38, Rr = 8, T = 10, B = 22;
    let lo = 0.6, hi = 1.1; for (const s of series) for (const v of s.v) if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    lo = Math.max(0, Math.floor(lo * 10) / 10); hi = Math.min(2, Math.ceil(hi * 10) / 10);
    const n = labels.length, x = (i) => L + ((W - L - Rr) * i) / (n - 1), y = (v) => T + (HH - T - B) * (1 - (Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo));
    let g = ""; const stp = hi - lo > 0.8 ? 0.2 : 0.1;
    for (let v = lo; v <= hi + 1e-9; v += stp) g += `<line x1="${L}" x2="${W - Rr}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)" stroke-width="${Math.abs(v - 1) < 1e-9 ? 1.8 : 0.6}"/><text x="${L - 4}" y="${y(v) + 3}" text-anchor="end">${Math.round(v * 100)}%</text>`;
    for (let i = 0; i < n; i += Math.max(1, Math.ceil(n / 8))) g += `<text x="${x(i)}" y="${HH - 6}" text-anchor="middle">${labels[i].slice(5).replace("-", "/")}</text>`;
    const paths = series.map((s) => `<polyline fill="none" stroke="${TONE[s.s.id]}" stroke-width="2" stroke-linejoin="round" points="${s.v.map((v, i) => (v == null ? "" : `${x(i).toFixed(1)},${y(v).toFixed(1)}`)).join(" ")}"><title>${esc(s.s.name)}</title></polyline>`).join("");
    return `<svg class="chart" viewBox="0 0 ${W} ${HH}" style="width:100%;height:auto" role="img" aria-label="累積回収率の推移">${g}${paths}</svg><div class="legend">${series.map((s) => `<span><i style="background:${TONE[s.s.id]}"></i>${esc(s.s.name)}</span>`).join("")}</div>`;
  }
  function perfTable(rows, note) {
    return `<div class="tblwrap"><table><thead><tr><th class="l">予想タイプ</th><th>的中率</th><th>回収率</th><th>平均配当</th><th>購入R</th><th>点/R</th></tr></thead><tbody>${S.stats.strategies.map((s) => { const r = rows[s.id]; return r && r.races ? `<tr><td>${avatar(s.id, 20)} ${esc(s.name)}</td><td class="num">${pct(r.hit_rate, 1)}</td><td class="num roi${r.roi >= 1 ? " up" : ""}">${pct(r.roi, 1)}</td><td class="num">${yen(r.avg_pay)}円</td><td class="num">${yen(r.races)}</td><td class="num">${(r.bets / r.races).toFixed(1)}</td></tr>` : ""; }).join("")}</tbody></table></div>${note ? `<p class="sub" style="margin:8px 0 0">${note}</p>` : ""}`;
  }
  function renderSeiseki(main, R) {
    const st = S.stats, bt = st.backtest, m = st.model, lg = bt.long, d = st.daily, last = d.dates.slice(-10).reverse();
    main.appendChild(el(`<div class="stack">
      <div class="pagehead" style="margin:0"><h2>成績</h2><div class="seg" role="group" aria-label="期間">${["7", "30", "all", "live"].map((k) => `<a href="${H.seiseki(k)}" aria-current="${k === R.period}" data-keep>${PNAME[k]}</a>`).join("")}</div></div>
      <div class="grid two">${rankCard(R.period)}<section class="card"><h2>累積回収率の推移</h2><p class="sub">${PNAME[R.period]}。購入額が2万円を超えた時点から表示</p>${lineChart(R.period)}</section></div>
      <section class="card"><h2>日別の回収率</h2><p class="sub">直近10日。赤は100%超え。1日単位では大きく上下します</p><div class="tblwrap"><table><thead><tr><th class="l">日付</th>${st.strategies.map((s) => `<th>${esc(s.name)}</th>`).join("")}</tr></thead><tbody>
        ${last.map((dt) => `<tr><td class="l"><a href="${H.yoso(S.index.dates.includes(dt) ? dt : S.index.latest)}" class="num" style="text-decoration:underline">${dlabel(dt)}</a></td>${st.strategies.map((s) => { const r = agg(s.id, dt, dt); return `<td class="num roi${r.roi >= 1 ? " up" : ""}">${r.bets ? pct(r.roi) : "-"}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div></section>
      <div class="grid two">
        ${lg ? `<section class="card"><h2>長期検証</h2><p class="sub">${lg.from} 〜 ${lg.to} より前（${yen(lg.n_races)}レース）。各時点で「それより前のデータだけ」で学習したモデルの予想を実際の結果と照合。買い目の設定はこの期間の成績で決めています。</p>${perfTable(lg.rows, "払戻は実際の確定払戻、オッズは推定値で判定しています。")}</section>` : ""}
        <section class="card"><h2>ブラインド検証</h2><p class="sub">${bt.from} 〜 ${bt.to}（${yen(bt.n_races)}レース）。学習にも設定選びにも一切使っていない期間。期間が短いので、当たりの少ないタイプほど数字が上下します。</p>${perfTable(bt.rows, "買い目は推定オッズで選び、払戻は実際の確定払戻で計算しています。")}</section></div>
      <div class="grid two"><section class="card"><h2>AIの基礎精度</h2><p class="sub">ブラインド検証期間での数値</p>
        <div class="tblwrap"><table><thead><tr><th class="l">指標</th><th>AI</th><th>比較</th></tr></thead><tbody>
        <tr><td>本命選手が1着</td><td class="num">${pct(m.win_acc, 1)}</td><td>1番車固定 <span class="num">${pct(m.car1_rate, 1)}</span>・ランダム <span class="num">${pct(m.uniform, 1)}</span></td></tr>
        <tr><td>本命選手が3着以内</td><td class="num">${pct(m.fav_top3, 1)}</td><td></td></tr>
        <tr><td>3連単 上位10点で的中</td><td class="num">${pct(m.tri_top10, 1)}</td><td></td></tr></tbody></table></div>
        <p class="sub" style="margin:8px 0 0">学習データ：${m.train_from} 〜 ${m.train_to} の ${yen(m.train_races)} レース</p></section>
      <section class="card"><h2>信頼度ランク別</h2><p class="sub">本命選手の1着率。AIの予測と実際がほぼ一致していれば、確率は信用できます</p>
        <div class="tblwrap"><table><thead><tr><th class="l">ランク</th><th>レース割合</th><th>AIの予測</th><th>実際</th></tr></thead><tbody>
        ${m.conf.map((c) => `<tr><td><span class="conf ${c.rank}">${c.rank}</span></td><td class="num">${pct(c.share)}</td><td class="num">${pct(c.pred, 1)}</td><td class="num">${pct(c.actual, 1)}</td></tr>`).join("")}</tbody></table></div></section></div></div>`));
  }

  // ================= 解説 =================
  function renderKaisetsu(main) {
    const m = S.stats.model;
    main.appendChild(el(`<div class="stack"><div class="pagehead" style="margin:0"><h2>解説</h2></div>
      <section class="card"><h2>${S.stats.strategies.length}人の予想師（予想タイプ）</h2><p class="sub">クリックするとその予想師の買い目一覧を開きます</p>
        <div class="whos">${S.stats.strategies.map((s) => `<a class="who oth" href="${H.yoso(S.index.latest, "all", s.id)}">${avatar(s.id, 40)}<div><b>${esc(s.name)}</b> <span class="muted">${esc(s.who)}・${s.label}・${s.min > 1 ? s.min + "点以上" : "1点"}</span><p class="why">${esc(s.aim || s.desc)}。</p></div></a>`).join("")}</div></section>
      <div class="grid two"><section class="card prose"><h2>予想の仕組み</h2>
        <ul><li><b>データ</b>：KEIRIN.JP（JKA）の出走表・結果 約${(m.train_races / 10000).toFixed(1)}万レース分（${esc(m.train_from)}〜）。JKAの許可を得て取得しています。選手ごとの1着・連対・3連対の率（長期・直近）、相手の強さを加味したレーティング、決まり手の傾向、クラス、間隔、当場成績を独自に集計。当日分は競走得点・級班・勝率などの詳しい出走表も使います。</li>
        <li><b>ライン</b>：競輪では同じ地区の選手が連携（ライン）を組むことが多いため、府県から地区を割り出し、同地区の人数・その中の順位・先行役（逃・両）の有無を特徴にしています。実際の並びとは異なることがあります。</li>
        <li><b>着順モデル</b>：出走選手の着順の並びそのものを学習し、1着・2車単・3連単の確率を計算します。</li>
        <li><b>オッズの推定</b>：実際のオッズは使わず、過去の払戻から「当たったらいくら付くか」を推定し、確率×推定オッズ＝期待値で買い目を選びます。</li>
        <li><b>確率の補正</b>：着順モデルの確率だけだと、人気のない組を過大評価しがちでした。そこで推定オッズから見た来やすさと合わせて、組ごとの確率を出し直しています。競輪は売上の25%が控除されるため、補正後の期待値は0.75前後が普通で、1.0を超える買い目はほとんどありません。</li>
        <li><b>本線と押さえ</b>：基準を満たした買い目が「本線」。タイプごとの最低点数に届くよう、同じ狙いの範囲から「押さえ」を足します（点線の枠）。</li>
        <li><b>買い目の基準</b>：検証期間の成績で、期間ごとに安定して成績が良かった設定を採用。期待値の合わないレースは見送ります。</li></ul></section>
      <section class="card prose"><h2>更新と注意</h2>
        <p>レースのある時間帯は30分〜1時間ごとに、当日・翌日の出走表と、終わったレースの結果を取り込みます。発走2分前に買い目を固定します。</p>
        <p>画面の見方：信頼度 S・A・B・C は本命選手が1着になる確率の高さ。期待値は「確率×推定オッズ」で、1.0が損益トントンです。</p>
        <div class="warn">予想は的中や利益を保証するものではありません。車券は控除率が約25%あり、長期的に回収率100%を超えるのは簡単ではありません。成績ページの数字を確認のうえ、余裕資金の範囲でお楽しみください。車券の購入は20歳から。私的利用のためのアプリです。</div>
        <p class="sub" style="margin-top:10px">モデル更新日 ${esc(S.stats.updated)} ・ データ出典：KEIRIN.JP（公益財団法人JKA）</p></section></div></div>`));
  }

  // ================= 共通 =================
  async function render(keepScroll) {
    const y = window.scrollY, R = S.route, main = $("#main");
    let day = null;
    if (R.date) { try { day = await loadDay(R.date); } catch { main.innerHTML = `<p class="empty">この日のデータを読み込めませんでした。</p>`; return; } }
    if (R !== S.route) return;
    document.querySelectorAll("nav.main a").forEach((a) => a.setAttribute("aria-current", a.dataset.tab === (R.name === "race" ? (S.from === "yoso" ? "yoso" : "races") : R.name) ? "page" : "false"));
    const d = R.date || S.index.latest;
    $("#nav-races").href = H.races(R.name === "yoso" || R.name === "yosan" || R.name === "race" ? d : S.index.latest); $("#nav-yoso").href = H.yoso(R.name === "yosan" || R.name === "race" ? d : S.index.latest); $("#nav-yosan").href = H.yosan(R.name === "yoso" || R.name === "race" ? d : S.index.latest); $("#nav-seiseki").href = H.seiseki();
    main.innerHTML = "";
    ({ home: renderHome, races: renderRaces, yoso: renderYoso, race: renderRace, yosan: renderYosan, seiseki: renderSeiseki, kaisetsu: renderKaisetsu })[R.name](main, R, day);
    const names = { home: "", races: "レース一覧", yoso: "予想", race: "レース", yosan: "予算プラン", seiseki: "成績", kaisetsu: "解説" };
    document.title = (names[R.name] ? names[R.name] + " | " : "") + "競輪AI予想";
    if (keepScroll === true) window.scrollTo(0, y); else if (typeof keepScroll === "number") window.scrollTo(0, keepScroll);
  }
  function onRoute() {
    const hash = location.hash || H.home(), click = S.clicked; S.clicked = null;
    S.prev = S.route; S.route = parse(hash);
    if (S.route.name === "yoso" || S.route.name === "races") S.from = S.route.name;
    if (S.route.name === "yoso") { S.type = S.route.type; store.set("type", S.type); }
    if (S.route.name === "seiseki") store.set("period", S.route.period);
    // リンクで進んだときは先頭へ（絞り込みリンクは位置を保つ）。戻る・進むのときは元の位置へ。
    render(click ? (click.keep ? true : 0) : (S.scroll[hash] ?? 0));
  }
  async function refresh() {
    try {
      const ix = await getJSON("data/index.json");
      if (ix.generated_at === S.index.generated_at) return;
      S.index = ix; S.cache = {}; S.stats = await getJSON("data/stats.json"); S.today = await loadDay(ix.latest);
      $("#updated").textContent = `更新 ${ix.generated_at}`; render(true);
    } catch {}
  }
  async function start() {
    try {
      [S.index, S.stats] = await Promise.all([getJSON("data/index.json"), getJSON("data/stats.json")]);
      S.today = await loadDay(S.index.latest);
      $("#updated").textContent = `更新 ${S.index.generated_at}`;
    } catch (e) { $("#main").innerHTML = `<p class="empty">データの読み込みに失敗しました。通信環境を確認して再読み込みしてください。</p>`; return; }
    document.addEventListener("click", (e) => { const a = e.target.closest && e.target.closest('a[href^="#/"]'); if (!a || e.defaultPrevented) return; S.scroll[location.hash || H.home()] = window.scrollY; S.clicked = { keep: a.hasAttribute("data-keep") }; if (a.getAttribute("href") === location.hash) S.clicked = null; }, true);
    window.addEventListener("hashchange", onRoute);
    window.addEventListener("scroll", () => { clearTimeout(S.st); S.st = setTimeout(() => { S.scroll[location.hash || H.home()] = window.scrollY; }, 150); }, { passive: true });
    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
    onRoute();
    setInterval(() => { if (!document.hidden) { refresh(); if (["home", "yoso", "race", "races"].includes(S.route.name)) render(true); } }, 5 * 60000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  }
  start();
  if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
})();
