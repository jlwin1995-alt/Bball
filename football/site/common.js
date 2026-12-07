"use strict";
// Helpers shared by the NFL page (app.js) and the college page (college/college.js).
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const num = (x, d = 1) => x == null || x === "" || Number.isNaN(+x) ? "" : Number(x).toFixed(d);

const makeStore = prefix => ({
  get(k, d) { try { const v = localStorage.getItem(prefix + k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(prefix + k, JSON.stringify(v)); } catch (e) {} },
});
// ---------- generic sortable table -------------------------------------------
function table(cols, rows, {sort = null, id = "t", rowClass = null} = {}) {
  const st = table.state[id] || (table.state[id] = {key: sort?.key, asc: sort?.asc ?? false});
  const sorted = [...rows];
  const col = cols.find(c => c.k === st.key);
  if (col) {
    const g = col.v || (r => r[col.k]);
    sorted.sort((a, b) => {
      const x = g(a), y = g(b);
      if (x == null || x === "") return 1;
      if (y == null || y === "") return -1;
      return (typeof x === "string" ? x.localeCompare(y) : x - y) * (st.asc ? 1 : -1);
    });
  }
  const head = cols.map(c => `<th class="${c.l ? "l" : ""} ${c.k === st.key ? "s " + (st.asc ? "asc" : "") : ""}" data-k="${c.k}" title="${esc(c.t || "")}">${c.h}</th>`).join("");
  const body = sorted.map(r => `<tr class="${rowClass ? rowClass(r) : ""}">` + cols.map(c => `<td class="${c.l ? "l" : ""}">${c.f ? c.f(r) : esc(r[c.k])}</td>`).join("") + "</tr>").join("");
  return `<div class="tw" data-tid="${id}"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}
table.state = {};
document.addEventListener("click", e => {
  const th = e.target.closest("th[data-k]");
  if (!th) return;
  const id = th.closest("[data-tid]").dataset.tid, st = table.state[id], k = th.dataset.k;
  st.asc = st.key === k ? !st.asc : false; st.key = k;
  render(true);
});

// ---------- small formatters ---------------------------------------------------
const adj = x => x == null ? "" : `<span class="${x > 1.005 ? "good" : x < 0.995 ? "bad" : "mut"}">${num((x - 1) * 100, 1)}%</span>`;
const signed = (x, d = 1) => x == null || x === "" ? "" : `<span class="${x > 0 ? "good" : x < 0 ? "bad" : "mut"}">${x > 0 ? "+" : ""}${num(x, d)}</span>`;

const plainSigned = x => x == null ? "" : (x > 0 ? "+" : "") + num(x, 1);
// change in error against a baseline: negative means the model made smaller misses, so negative is the good colour
const vsBase = x => x == null ? "" : `<span class="${x < 0 ? "good" : x > 0 ? "bad" : "mut"}">${x > 0 ? "+" : ""}${num(x, 1)}%</span>`;
const pc1 = (h, n) => n ? `${(h / n * 100).toFixed(1)}% <span class="mut">(${h}/${n})</span>` : "—";

// Side-by-side team comparison (away left, home right): one row per stat with both values, rank in the league, and a bar split by the two values.
// The better side of each row is highlighted (higher for what a team gains, lower for what it allows and for turnovers).
function compareCard(T, away, home) {
  const a = T?.teams?.[away], h = T?.teams?.[home];
  if (!a || !h) return "";
  const row = r => {
    const x = a[r.k], y = h[r.k];
    if (x == null || y == null) return "";
    const tot = Math.abs(x) + Math.abs(y), pa = tot ? Math.abs(x) / tot * 100 : 50;
    const better = r.neutral || x === y ? 0 : ((x > y) === r.higher ? -1 : 1);       // -1 = away side better, 1 = home side better
    const cell = (v, rk, win) => `<b class="${win ? "win" : ""}">${num(v, r.dp)}</b> <span class="mut">#${rk}</span>`;
    return `<div class="cmp"><div class="cmpv l">${cell(x, a[r.k + "_rk"], better === -1)}</div><div class="cmpl">${esc(r.label)}${r.neutral ? ' <span class="mut">(#1 = highest)</span>' : ""}
      <div class="cmpbar"><i class="${better === -1 ? "win" : ""}" style="width:${pa.toFixed(1)}%"></i><i class="${better === 1 ? "win" : ""}" style="width:${(100 - pa).toFixed(1)}%"></i></div></div>
      <div class="cmpv r">${cell(y, h[r.k + "_rk"], better === 1)}</div></div>`;
  };
  return `<div class="cmpcard"><h3>Team comparison <span class="mut">· per game, ${a.g} and ${h.g} games · #rank of ${T.n} (1 = best)</span></h3>
    <div class="cmphead"><span>${esc(away)}</span><span>${esc(home)}</span></div>${T.rows.map(row).join("")}
    <p class="mut cmpnote">${T.note || ""}</p></div>`;
}

// Game page: what each of the two DEFENCES has allowed, laid out from the offence's side (the away offence meets the home defence, and the other way round). `sections` = [{title, rows: the
// defence rows the ranks are taken over, lines: [{h, tip, get(d), f(v), rk?(d) (a rank the data already carries), rank: false, lg?}]}]. #1 = the most generous defence; green = top 10 most generous
// (an easy matchup for the offence), red = bottom 10 (a tough one). Reference only: the model's own use of these numbers is the matchup multipliers on the Matchups tab.
function defenceCard(g, sections, note) {
  const find = (rows, t) => rows.find(r => r.team === t);
  const head = (a, b) => `<tr><th class="l"></th><th>${esc(a)} offence vs ${esc(b)} D</th><th>${esc(b)} offence vs ${esc(a)} D</th><th>League</th></tr>`;
  const body = sections.map(s => {
    const dh = find(s.rows, g.home), da = find(s.rows, g.away);          // the home defence faces the away offence
    if (!dh || !da) return "";
    const n = s.rows.length;
    const cell = (l, d) => {
      const v = l.get(d);
      if (v == null || Number.isNaN(v)) return `<td></td>`;
      const rk = l.rank === false ? null : l.rk ? l.rk(d) : 1 + s.rows.filter(r => l.get(r) != null && l.get(r) > v).length;
      const cls = rk == null ? "" : rk <= 10 ? "good" : rk > n - 10 ? "bad" : "";
      return `<td class="${cls}"><b>${l.f(v)}</b>${rk != null ? ` <small class="mut">#${rk}</small>` : ""}</td>`;
    };
    return `<tr class="dcsec"><td colspan="4">${esc(s.title)}</td></tr>` + s.lines.map(l => `<tr><td class="l" ${l.tip ? `title="${esc(l.tip)}"` : ""}>${esc(l.h)}</td>${cell(l, dh)}${cell(l, da)}<td class="mut">${l.lg == null ? "" : l.f(l.lg)}</td></tr>`).join("");
  }).join("");
  if (!body) return "";
  return `<div class="cmpcard dcard"><table class="dc">${head(g.away, g.home)}${body}</table><p class="mut cmpnote">${note || ""}</p></div>`;
}

// Depth-chart role: {slot: "WR2", rank, st: 1 if a starter, share?}. NFL = the ESPN depth chart (via nflverse); college = inferred from the last three games' usage.
const depthTip = (inferred, ts) => inferred ? "Inferred from who has actually been used in the team's last three games (college has no depth-chart feed). Share = fraction of the group's recent volume." : `ESPN depth chart as of ${ts ? new Date(ts).toLocaleString(undefined, {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}) : "the last update"}. Starter = QB/RB/TE rank 1, WR ranks 1-3. Teams can change it before kickoff: check the inactive list 90 minutes out.`;
const outFlag = s => /^(out|ir)/i.test(s || "") ? "OUT" : /doubt/i.test(s || "") ? "DOUBTFUL" : "";
// A starter the injury report has ruled out (or all but) is the one thing on the board the projection does NOT already know: his volume is not handed to teammates.
const starterOut = r => r.depth?.st && outFlag(r.status);
const depthPill = (d, tip, status) => {
  const f = d?.st ? outFlag(status) : "";
  return d ? `<span class="pill ${f ? "bad" : d.st ? "start" : "bkp"}" title="${esc(f ? `Listed ${f} on the injury report. ${tip}` : tip)}">${d.st ? "★ " : ""}${esc(d.slot)}${f ? ` · ${f}` : ""}${!f && d.share != null ? ` <span class="zs">${Math.round(d.share * 100)}%</span>` : ""}</span>` : `<span class="mut" title="${esc(tip)}">—</span>`;
};
// A player with fewer than THIN_G games of history is a thin sample: his projection is mostly the prior, so no lean is flagged for him (the sigma is still shown).
const THIN_G = 3;
const isThin = p => p.g != null && p.g < THIN_G;
// A teammate of a starter the injury report lists OUT (same position, RB or WR): his projected volume is the model's re-spread, not an observation, and it
// is still low on average (WR teammates 4.3 targets projected vs 5.2 actual), which would bias leans toward the UNDER. No lean is flagged for him.
const isShift = p => !!p.shift;
const isRet = p => !!p.ret;
const noLean = p => isThin(p) || isShift(p) || isRet(p);
const shiftTag = p => isShift(p) ? ` <span class="pill bkp" title="A starter at his position is listed OUT. His volume is the model's re-spread of that starter's share, so no lean is flagged.">role shift</span>` : "";
const thinTag = p => isThin(p) ? ` <span class="pill bkp" title="Only ${p.g} game${p.g === 1 ? "" : "s"} of history: the projection is mostly the league prior, so no lean is flagged.">thin</span>` : "";
const retTag = p => isRet(p) ? ` <span class="pill bkp" title="A starter who has missed games or left one early lately: his history understates the role he is expected to have back, so no lean is flagged.">returning</span>` : "";
const depthCol = (tip, inferred) => ({k: "depth", h: "Depth", l: 1, t: tip, v: r => r.depth ? (starterOut(r) ? -1 : (r.depth.st ? 0 : 1) * 100 + r.depth.rank) : 999, f: r => depthPill(r.depth, tip, r.status) + thinTag(r) + shiftTag(r) + retTag(r)});

// A player's name that opens his game on the Game page (Lines tab): sets the board's game and highlights his row.
const gbLink = (name, game, id) => `<a href="#Game" class="plink" data-game="${esc(game)}" data-pid="${esc(id)}" title="Open this player's game on the Game page">${esc(name)}</a>`;
document.addEventListener("click", e => {
  const a = e.target.closest?.("a.plink");
  if (a && typeof F !== "undefined") { F.game = a.dataset.game; F.focus = a.dataset.pid; }
});
const focusRow = r => typeof F !== "undefined" && F.focus && r.id === F.focus ? "focus" : "";

// ---- Fantasy points (PrizePicks) ----
// The player's MEDIAN points under the PrizePicks scoring become a mean-adjusted projection (cfg.mean = [a, b]: mean = a + b x median, fitted on the backtest, since a
// median sits below the mean and PrizePicks' lines sit at about the mean), and the lean is (mean - line) / sigma with sigma = cfg.sigma[0] + cfg.sigma[1] x mean.
// MORE = over, LESS = under. Only STRONG (0.5 sigma or more) is flagged; thin samples and role-shift players never are. A LESS pick is not voided by an early exit.
function fpBuild(FPD, byId, medianPts) {
  if (!FPD?.rows?.length || !FPD.cfg) return [];
  const [m0, m1] = FPD.cfg.mean, [s0, s1] = FPD.cfg.sigma;
  return FPD.rows.map(r => {
    const p = byId[r.id];
    if (!p) return null;
    const med = medianPts(p), mean = m0 + m1 * med, sd = s0 + s1 * mean, z = (mean - r.line) / sd, st = Date.now() >= Date.parse(r.commence);
    return {...r, p, med, mean, sd, z, started: st, side: z > 0 ? "MORE" : "LESS", pm: FB.normCdf(z), tier: !st && Math.abs(z) >= 0.5 && !noLean(p) && med > 0 ? "strong" : ""};
  }).filter(Boolean);
}
function fpSection(FPD, byId, medianPts, F) {
  if (!FPD) return "";
  const head = `<h2 style="margin-top:28px">Fantasy points (PrizePicks)</h2>`;
  if (!FPD.cfg) return `${head}<p class="sub">PrizePicks fantasy-points lines are being collected, but the mean-adjustment and spread for this league need more backtest rows before a lean can be shown.</p>`;
  const rows = fpBuild(FPD, byId, medianPts).filter(r => (!F.q || (r.name + " " + r.team).toLowerCase().includes(F.q.trim().toLowerCase())) && (!F.pos || r.p.pos === F.pos));
  if (!rows.length) return `${head}<p class="sub">No PrizePicks fantasy-points lines yet: they post close to kickoff for each team's main players, and this fills in on its own.</p>`;
  const cols = [{k: "name", h: "Player", l: 1, f: r => gbLink(r.name, r.p.game, r.id) + thinTag(r.p) + shiftTag(r.p) + retTag(r.p)}, {k: "pos", h: "Pos", l: 1, f: r => esc(r.p.pos)}, {k: "team", h: "Team", l: 1},
    {k: "game", h: "Game", l: 1, f: r => esc(r.game) + (r.started ? ` <span class="pill hot">LIVE</span>` : "")},
    {k: "med", h: "Median", t: "The model's median points under the PrizePicks scoring", f: r => num(r.med)}, {k: "mean", h: "Mean-adj", t: "Median turned into a mean (backtest fit)", f: r => num(r.mean)},
    {k: "line", h: "Line", v: r => r.line, f: r => num(r.line, 1)}, {k: "z", h: "Lean σ", t: "(mean-adjusted projection - line) / sigma. Positive = MORE", v: r => Math.abs(r.z), f: r => `${r.z > 0 ? "+" : ""}${num(r.z, 2)}`},
    {k: "pick", h: "Lean", l: 1, v: r => r.tier ? Math.abs(r.z) : 0, f: r => r.tier ? `<span class="pill lean-strong" title="STRONG: 0.5 sigma or more. Ungraded for this market so far.">STRONG ${r.side}</span>` : ""},
    {k: "pm", h: "P(MORE)", t: "Model probability the player clears the line (normal around the mean-adjusted projection)", f: r => num(r.pm * 100, 0) + "%"}];
  return `${head}<p class="sub">${rows.length} lines, last updated ${esc(new Date(FPD.updated).toLocaleString(undefined, {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}))}. Median projection under the PrizePicks scoring, turned into a mean-adjusted projection and compared with the PrizePicks line in standard deviations (σ ≈ ${num(FPD.cfg.sigma[0], 1)} + ${num(FPD.cfg.sigma[1], 2)} × projection). Only STRONG (0.5σ or more) is flagged, and no pick is flagged for thin-sample or role-shift players. This market has no sportsbook price, so there is no vig to remove; check the break-even for your entry type. A LESS pick is not voided by an early exit, but a MORE pick can be (first-half exit, no return).</p>
    ${table(cols, rows, {id: "fp", sort: {key: "z"}, rowClass: r => r.started ? "started" : r.tier ? "lean-strong-row" : ""})}`;
}

// PFF display helpers shared by the NFL and college pages (matchup strength pill, alignment cell)
const MU_TIP = "Strength of the opposing coverage against his position group (PFF receiver-versus-defender data, season to date): the target-weighted coverage grade of the defenders thrown at by that group. Rank 32 = the weakest coverage in the league. A visual aid only: tested as a model input it did not improve the projections.";
const muCell = m => !m ? "" : `<span class="pill mu-${m.label.toLowerCase()}" title="${esc(MU_TIP)}${m.defs?.length ? "\n\nLikely coverage: " + m.defs.map(d => `${d.name} (${d.pos}, coverage ${d.rk}/${d.n}, ${d.share}% of the group's targets)`).join("; ") : ""}">${m.label} <span class="zs">${m.rank}/${m.of}</span></span>`;
const roleCell = ro => !ro ? "" : `<span title="Slot ${ro.sl}% · Wide ${ro.wd}% · Inline ${ro.il}% · Backfield ${ro.bk}% of his pass routes, last 3 games (PFF)">${esc(ro.label)}</span>`;

// usage-trend display helpers shared by the NFL and college pages
const moveCell = (v, pts = true) => v == null ? "" : `<span class="${v >= 5 ? "good" : v <= -5 ? "bad" : "mut"}">${v > 0 ? "+" : ""}${num(v, 1)}${pts ? "" : "%"}</span>`;
function spark(a) {
  if (!a || a.length < 2) return "";
  const w = 70, h = 18, mx = Math.max(...a, 1), mn = Math.min(...a, 0), step = w / (a.length - 1);
  const pts = a.map((v, i) => `${(i * step).toFixed(1)},${(h - 1 - (v - mn) / (mx - mn || 1) * (h - 2)).toFixed(1)}`).join(" ");
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>`;
}

// Recent usage beside a player on the Game page: his main share of the team's work over the last 3 games, the move against the games before, and the weekly line.
// RB: carries + targets (receptions in college); WR/TE and everyone else with targets: target share (reception share in college). Display only.
const USAGE_TIP = "Share of the team's work, last 3 games, and the move in points against the games before (green/red at 5+). RB: carries + targets (college: carries + receptions). WR/TE: target share (college: reception share). The line is week by week. Display only: usage trends have not improved the projections.";
function usageCell(u, college) {
  if (!u) return "";
  const k = u.pos === "RB" ? "opp" : college ? "rec" : "tgt", lab = u.pos === "RB" ? "opp" : college ? "rec" : "tgt";
  if (u[k + "_r"] == null) return "";
  const flag = u.flag ? `<span class="pill ${u.flag === "RISING" ? "lean-strong" : "lean-lean"}">${u.flag}</span> ` : "";
  const bits = [`${lab} ${num(u[k + "_b"])}% → ${num(u[k + "_r"])}%`, u.snap_r != null ? `snaps ${num(u.snap_b, 0)}% → ${num(u.snap_r, 0)}%` : "",
    u.pos === "RB" && u.car_r != null ? `carries ${num(u.car_b)}% → ${num(u.car_r)}%` : "", u.tm_d != null ? `team volume ${u.tm_d > 0 ? "+" : ""}${num(u.tm_d, 1)}%` : ""].filter(Boolean);
  return `<span title="${esc(bits.join("\n"))}">${flag}<span class="mut">${lab}</span> <b>${num(u[k + "_r"])}%</b> ${moveCell(u[k + "_d"])} ${spark((u[k + "_w"] || []).map(v => v ?? 0))}</span>`;
}
const usageCol = (getU, college) => ({k: "utr", h: "Usage trend", l: 1, t: USAGE_TIP, v: r => { const u = getU(r); return u ? u[(u.pos === "RB" ? "opp" : college ? "rec" : "tgt") + "_r"] : null; }, f: r => usageCell(getU(r), college)});

const mktLabel = s => D.meta?.markets?.[s]?.label || D.lines?.specs?.[s]?.label || s;
// Opposing defence tier on a market (toughest 8 / middle 16 / softest 8 of 32, by allowed per game to the position group going into the week) and what the lines actually did against that tier.
const HR_TIP = "How the opposing defence ranks against this player's position group on this market (allowed per game this season; SOFT = softest 8, TOUGH = toughest 8). Hover for the actual hit rates against that tier. Display only.";
const HR_LAB = {tough: "TOUGH", mid: "MID", soft: "SOFT"}, HR_CLS = {tough: "mu-hard", mid: "mu-even", soft: "mu-great"};
function oppTierCell(r) {
  const x = D.hitrates?.tiers?.[r.stat]?.[r.opp];
  if (!x) return "";
  const H = D.hitrates, own = H.lines?.find(l => l.stat === r.stat && l.tier === x.tier), all = H.lines?.find(l => l.stat === "all" && l.tier === x.tier), h = H.hist?.find(l => l.stat === r.stat && l.tier === x.tier);
  const tip = [`${r.opp} ranks ${x.rank} of ${x.of} (1 = toughest) against this position group on ${r.stat}.`,
    all ? `This season's graded lines against ${HR_LAB[x.tier].toLowerCase()} defences: the OVER hit ${num(all.over, 0)}% (${all.n} lines); the model's side ${num(all.model, 0)}%.` : "",
    own && own.n >= 20 ? `This market only: Over ${num(own.over, 0)}% (${own.n}).` : "",
    h ? `${H.years}, a line at the projection: actual went over ${num(h.over, 0)}% of ${h.n} games, actual / projected ${h.ratio}, median miss ${h.miss > 0 ? "+" : ""}${h.miss}.` : ""].filter(Boolean).join("\n");
  return `<span class="pill ${HR_CLS[x.tier]}" title="${esc(tip)}">${HR_LAB[x.tier]} <span class="zs">${x.rank}/${x.of}</span></span>${all ? ` <span class="mut">Over ${num(all.over, 0)}%</span>` : ""}`;
}
const MAIN_MKT = {QB: "passY", RB: "rushY", WR: "recY", TE: "recY"};
const oppMain = r => MAIN_MKT[r.pos] ? oppTierCell({stat: MAIN_MKT[r.pos], opp: r.opp}) : "";
const oppMainCol = {k: "odm", h: "Opp D tier", l: 1, t: HR_TIP + " Shown for his main market: passing yards (QB), rushing yards (RB), receiving yards (WR / TE).", v: r => D.hitrates?.tiers?.[MAIN_MKT[r.pos]]?.[r.opp]?.rank ?? null, f: oppMain};
function hitrateTable() {
  const H = D.hitrates; if (!H) return "";
  const tiers = ["tough", "mid", "soft"], lab = {tough: "Toughest quarter", mid: "Middle half", soft: "Softest quarter"};
  const stats = ["all", ...new Set((H.hist || []).map(x => x.stat))];
  const rows = stats.map(s => ({s, ...Object.fromEntries(tiers.flatMap(t => [[t + "_l", H.lines?.find(x => x.stat === s && x.tier === t)], [t + "_h", H.hist?.find(x => x.stat === s && x.tier === t)]]))}));
  const cols = [{k: "s", h: "Market", l: 1, f: r => r.s === "all" ? "<b>All markets</b>" : esc(mktLabel(r.s))},
    ...tiers.flatMap(t => [{k: t + "_l", h: `${lab[t]}: lines, Over %`, t: "This season's graded consensus lines: share that went OVER (pushes dropped), and the number of lines", v: r => r[t + "_l"]?.over, f: r => r[t + "_l"] ? `${num(r[t + "_l"].over, 0)}% <span class="mut">n=${r[t + "_l"].n}</span>` : ""},
      {k: t + "_h", h: `${lab[t]}: ${H.years} over projection %`, t: `${H.years} walk-forward: share of games where the actual went over the model's projection (a line at the projection)`, v: r => r[t + "_h"]?.over, f: r => r[t + "_h"] ? `${num(r[t + "_h"].over, 0)}% <span class="mut">n=${r[t + "_h"].n}</span>` : ""}])];
  return `<h3>Actual hit rates against the toughest and softest defences</h3><p class="sub">Defences are ranked on each market by what they allowed per game to that position group going into the week. "Lines" is how often the OVER actually hit on this season's posted consensus lines; the ${H.years} columns use the model's projection as the line (no historical lines). ${H.note || ""} Break-even at -110 is 52.4%. Display only.</p>${table(cols, rows, {id: "hrt"})}`;
}

// High-total games: the market total, in tiers fitted on completed games (README "High-scoring games"). Players in the top total tercile beat their projections more often (NFL 1.17 actual / projected
// vs 1.10; college 1.12 vs 1.07); nothing in the projections uses the total. Before a college total is posted, the teams' scoring and points-allowed averages stand in (top quintile).
const TOT_TIERS = {nfl: {hi: 47, shoot: 50, tip: "NFL, weeks 5+ of 2023-25 (855 games): market total 50+ averaged 53.1 actual points (34% reached 55+), under 45 averaged 42.3 (16%). Players in the top-third totals (47+) beat their projection 53% of the time (actual / projected points 1.17) against 49% (1.10) in lower-total games."},
  cfb: {hi: 55, shoot: 62, exp: 58, tip: "College, weeks 5+ of 2025-26 (802 games): market total 62+ averaged 65.3 actual points (56% reached 65+), under 55 averaged 49.4 (17.5%). Players in the top-third totals (55+) beat their projection 50% of the time (actual / projected points 1.12) against 46% (1.07)."}};
function totalFlag(g, college) {
  const T = TOT_TIERS[college ? "cfb" : "nfl"];
  if (g.total != null) {
    const lvl = g.total >= T.shoot ? "shoot" : g.total >= T.hi ? "high" : "";
    return lvl ? {lvl, label: lvl === "shoot" ? "SHOOTOUT" : "HIGH TOTAL", tip: `Market total ${g.total}. ${T.tip}`} : null;
  }
  if (college && g.exp_total != null && g.exp_total >= T.exp) return {lvl: "model", label: "HIGH TOTAL (model)", tip: `No market total yet; the teams' scoring and points-allowed averages give an expected total of ${g.exp_total} (top fifth of games: actual 58.3 vs 50.8 for the rest, 35% reaching 65+ against 20%). ${T.tip}`};
  return null;
}
const totalPill = (g, college) => { const f = totalFlag(g, college); return f ? ` <span class="pill ${f.lvl === "shoot" ? "hot" : "lean-lean"}" title="${esc(f.tip)}">${f.label}</span>` : ""; };
const totalTag = (g, college) => { const f = totalFlag(g, college); return f ? " · " + f.label : ""; };

// Calibrated P(over): the model's P(over) at a posted line has been overconfident (about 60% on the side it picks, hit about 52% this season), so it is shrunk toward 50% by a factor beta
// fitted per league and per side on every graded line (`calprob.json`, refit on each refresh): Cal P = 0.5 + beta x (P - 0.5). Display only; the projections and lean tiers are unchanged.
const calBeta = po => { const C = D.calprob; const b = C && (po > 0.5 ? C.over : C.under); return b && b.beta != null ? b.beta : null; };
const calP = po => { const b = calBeta(po); return b == null ? null : 0.5 + b * (po - 0.5); };
const calTip = () => { const C = D.calprob; if (!C) return "Calibrated probability"; const s = k => C[k] && C[k].beta != null ? `${C[k].beta} ± ${C[k].se} (n=${C[k].n})` : "not enough lines yet";
  return `Cal P(over) = 0.5 + beta × (model P − 0.5). The model's P(over) has been overconfident: on the side it picks it averaged ${C.model_conf}% and hit ${C.actual_hit}% over ${C.n} graded lines (weeks ${C.weeks.join(", ")}). beta, Overs ${s("over")}, Unders ${s("under")}; refit on every refresh. Display only.`; };

// Typical range of a projection (`ranges.json`, refit by pipeline/ranges.py): in walk-forward backtests the actual result landed between "low" and "high" 80% of the time (10th to 90th percentile of
// actual - projection, by position, stat and projection size). Display only. Points are fitted in Full PPR; other presets are scaled by shown/PPR.
const rangeAt = (stat, pos, x) => {
  const g = D.ranges?.[stat]?.[pos]; if (!g || !g.bins?.length || !(x >= g.min)) return null;
  const b = g.bins; let lo, hi;
  if (x <= b[0][0]) [, lo, hi] = b[0]; else if (x >= b[b.length - 1][0]) [, lo, hi] = b[b.length - 1];
  else { const i = b.findIndex(v => v[0] >= x), a = b[i - 1], c = b[i], t = (x - a[0]) / (c[0] - a[0]); lo = a[1] + t * (c[1] - a[1]); hi = a[2] + t * (c[2] - a[2]); }
  return [Math.max(0, x + lo), x + hi];
};
const RANGE_TIP = "Typical range: in past weeks the actual result landed between these two numbers 80% of the time (10th to 90th percentile of the miss for this position and projection size, from walk-forward backtests). It is a spread of outcomes around the median projection, not a floor or a ceiling, and the top end is further from the projection than the bottom.";
const statRange = (stat, pos, x, dec = 0) => { const r = rangeAt(stat, pos, x); return r ? `${num(r[0], dec)}–${num(r[1], dec)}` : ""; };
const ptsRange = r => { const ppr = r.c.ppr, g = rangeAt("pts", r.pos, ppr); if (!g || !(ppr > 0)) return null; const s = r.c.pts / ppr; return [g[0] * s, g[1] * s]; };
const rangeCol = () => ({k: "crng", h: "Range", t: RANGE_TIP + (CFG.mean ? " (Built around the median; the column beside it is the mean.)" : ""), v: r => ptsRange(r)?.[1] ?? null, f: r => { const g = ptsRange(r); return g ? `<span class="mut">${num(g[0], 0)}–${num(g[1], 0)}</span>` : ""; }});
const rg = (stat, r, x, html, dec = 0) => { const g = statRange(stat, r.pos, x, dec); return g && html !== "" ? `<span title="${esc("Typical range " + g + " (80% of past outcomes)")}" style="cursor:help">${html}</span>` : html; };

// "Cleared N of M": how many of his last games beat this posted line (box scores, `hist.json`; display only). A lean that goes against his own record is flagged: an UNDER on a player who cleared the line in 40% or more of
// his recent games, an OVER on one who cleared it in 30% or less (high-confidence college Unders hit 52% when he had cleared the line in 40%+ of his prior games, 57% otherwise).
// Consistency of a player's Full PPR fantasy points over his last (up to 10) games (`hist.json` stat "fp"; display only, nothing feeds the model). Needs 5+ games and a 3+ point average.
// cv = sd / mean: Steady <= 0.45, Average under 0.75, Volatile above. Boom = a game at 1.5x his median or more, bust = at 0.5x or less. Volatile with 2+ booms and 2+ busts = Boom/bust;
// more booms than busts = Spiky; otherwise plain Volatile (mostly down-swings). Bars: green = boom, red = bust, grey = the rest; the dotted line is his median.
const consistOf = id => {
  const v = D.hist?.[id]?.fp;
  if (!v || v.length < 5) return null;
  const mean = v.reduce((a, b) => a + b, 0) / v.length, s = [...v].sort((a, b) => a - b), med = (s[(v.length - 1) >> 1] + s[v.length >> 1]) / 2;
  if (mean < 3 || med <= 0) return null;
  const sd = Math.sqrt(v.reduce((a, b) => a + (b - mean) ** 2, 0) / v.length), cv = sd / mean;
  const boom = v.filter(x => x >= 1.5 * med).length, bust = v.filter(x => x <= 0.5 * med).length;
  const [label, cls] = cv <= 0.45 ? ["Steady", "steady"] : cv < 0.75 ? ["Average", "avg"] : boom >= 2 && bust >= 2 ? ["Volatile · Boom/bust", "vol"] : boom > bust ? ["Volatile · Spiky", "vol"] : ["Volatile", "vol"];
  return {label, cls, v, med, mean, cv, boom, bust};
};
const consistCell = id => {
  const c = consistOf(id);
  if (!c) return "";
  const w = 5, gap = 1, h = 18, n = c.v.length, mx = Math.max(...c.v, 1), W = n * (w + gap);
  const bars = c.v.map((x, i) => { const bh = Math.max(1.5, x / mx * h), col = x >= 1.5 * c.med ? "var(--good)" : x <= 0.5 * c.med ? "var(--bad)" : "var(--mut)";
    return `<rect x="${i * (w + gap)}" y="${(h - bh).toFixed(1)}" width="${w}" height="${bh.toFixed(1)}" fill="${col}" opacity="${x >= 1.5 * c.med || x <= 0.5 * c.med ? 1 : 0.55}"/>`; }).join("");
  const my = (h - c.med / mx * h).toFixed(1);
  const tip = `Last ${n} games, Full PPR points: ${c.v.map(x => x.toFixed(1)).join(", ")}. Median ${c.med.toFixed(1)}, mean ${c.mean.toFixed(1)}, sd/mean ${c.cv.toFixed(2)}; ${c.boom} boom game${c.boom === 1 ? "" : "s"} (1.5x median or more), ${c.bust} bust (0.5x or less).`;
  return `<span class="cons" title="${esc(tip)}"><span class="pill cons-${c.cls}">${esc(c.label)}</span> <svg width="${W}" height="${h}" viewBox="0 0 ${W} ${h}"><line x1="0" x2="${W}" y1="${my}" y2="${my}" stroke="var(--mut)" stroke-width="0.8" stroke-dasharray="2 2"/>${bars}</svg></span>`;
};
const consistCol = () => ({k: "cons", h: "Consistency", l: 1, t: "How steady his Full PPR points have been over the last 10 games (hover a row for the games). Volatile = sd / mean 0.75 or more; Spiky = mostly flat with upward spikes; Boom/bust = both big and small games. A description of the past, not a lean.",
  v: r => consistOf(r.id)?.cv ?? null, f: r => consistCell(r.id)});
// Player bias tag (display only; pipeline/player_bias.py writes bias.json): a player who has beaten (▲) or missed (▼) his projection by a lot, game after game, in a stat where such flags have kept their direction
// (NFL rushing yards and carries 63-69%, college rushing and receiving yards 60-66%; README 2026-12-04). Mean miss is against the league's average miss, per game. A description of the past, not a lean.
const BIAS_LAB = {rushY: "rush", car: "carries", recY: "rec yds"};
const biasTag = id => {
  const b = D.bias?.[id]; if (!b) return "";
  return Object.entries(b).map(([st, [dir, mean, n, z, l3]]) => `<span class="pill bias-${dir === "over" ? "up" : "dn"}" title="${esc(`Has run ${Math.abs(mean)} ${dir === "over" ? "above" : "below"} his projection per game in ${BIAS_LAB[st] || st} over ${n} games (z ${z}, last 3 ${l3 > 0 ? "+" : ""}${l3}), against the league's average miss. In 2026, flags like this kept their direction about 60-69% of the time. A description of the past, not a lean.`)}">${dir === "over" ? "▲" : "▼"} ${BIAS_LAB[st] || st} ${mean > 0 ? "+" : ""}${Math.round(mean)}</span>`).join(" ");
};
const histOf = (id, stat) => D.hist?.[id]?.[stat] || null;
const histRate = (id, stat, line) => { const h = histOf(id, stat); return h && line != null && h.length >= 3 ? h.filter(v => v > line).length / h.length : null; };
const histCell = (id, stat, line, z) => {
  const h = histOf(id, stat); if (!h || line == null) return "";
  if (h.length < 3) return `<span class="mut" title="Only ${h.length} game${h.length === 1 ? "" : "s"} on record">n&lt;3</span>`;
  const k = h.filter(v => v > line).length, rate = k / h.length, against = z != null && ((z < 0 && rate >= 0.4) || (z > 0 && rate <= 0.3));
  return `<span class="${against ? "bad" : ""}" style="cursor:help" title="${esc(`Last ${h.length} games (oldest first): ${h.join(", ")}\nBeat the line ${line} in ${k} of ${h.length} (${Math.round(rate * 100)}%)${against ? "\nThe lean goes against his own record" : ""}`)}">${k}/${h.length}${against ? " ⚠" : ""}</span>`;
};
