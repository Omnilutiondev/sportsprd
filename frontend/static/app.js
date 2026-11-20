"use strict";

const API = "api/v1";
const GATE_KEY = "sportsprd.adult.v1";

const $ = (sel) => document.querySelector(sel);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k === "html") node.innerHTML = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined) node.setAttribute(k, v);
  }
  for (const child of children) {
    if (child === null || child === undefined) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

async function getJSON(path) {
  const resp = await fetch(path, { headers: { Accept: "application/json" } });
  if (!resp.ok) throw new Error(`${path} returned ${resp.status}`);
  return resp.json();
}

async function postJSON(path) {
  const resp = await fetch(path, { method: "POST", headers: { Accept: "application/json" } });
  if (!resp.ok) throw new Error(`${path} returned ${resp.status}`);
  return resp.json();
}

const pct = (v) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(1)}%`);
const fixed = (v, d = 3) => (v === null || v === undefined ? "—" : Number(v).toFixed(d));

const MARKET_LABELS = { moneyline: "Win estimate", totals: "Total estimate" };
const marketLabel = (market) => MARKET_LABELS[market] || String(market || "Estimate");
function modelVersionLabel(version) {
  const match = String(version || "").match(/^(hockey|tennis|volleyball|esports)-(moneyline|totals)-(.+)$/);
  if (!match) return version || "—";
  const sport = match[1][0].toUpperCase() + match[1].slice(1);
  return `${sport} ${marketLabel(match[2]).toLowerCase()} · ${match[3].replace("T", " ")}`;
}
function leanTeam(name, abbrev, sport) {
  if (abbrev) return String(abbrev).toUpperCase();
  const text = String(name || "").trim();
  if (!text) return "—";
  if (sport === "tennis") {
    const parts = text.split(/\s+/);
    return parts[parts.length - 1];
  }
  return text;
}

function gameLabel(event) {
  if (event.sport === "esports") return event.title || event.league || "Esports";
  return event.league || "—";
}

function displayName(name, abbrev) {
  const text = String(name || "").trim();
  if (!text) return "";
  if (abbrev && text.toLowerCase() === String(abbrev).toLowerCase()) return "";
  if (text === text.toLowerCase()) {
    return text.replace(/\b[a-z]/g, (letter) => letter.toUpperCase());
  }
  return text;
}

function when(iso) {
  if (!iso) return "—";
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short", month: "short", day: "numeric",
    hour: "numeric", minute: "2-digit",
  }).format(new Date(iso));
}

function ago(seconds) {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 90) return `${Math.max(0, Math.round(seconds))}s ago`;
  if (seconds < 5400) return `${Math.round(seconds / 60)}m ago`;
  if (seconds < 172800) return `${Math.round(seconds / 3600)}h ago`;
  return `${Math.round(seconds / 86400)}d ago`;
}

function rail(probability, raw, high) {
  const wrap = el("div", { class: `rail${high ? " high" : ""}`, role: "img" });
  wrap.setAttribute("aria-label", `Calibrated probability ${pct(probability)}`);
  wrap.append(el("span", { class: "mid" }));
  if (typeof raw === "number" && Number.isFinite(raw)) {
    const ghost = el("span", { class: "ghost" });
    ghost.style.left = `${Math.min(99, Math.max(1, raw * 100))}%`;
    ghost.title = `Raw model output ${pct(raw)}`;
    wrap.append(ghost);
  }
  const marker = el("span", { class: "marker" });
  marker.style.left = `${Math.min(99, Math.max(1, probability * 100))}%`;
  wrap.append(marker);
  return wrap;
}

function errorState(label, retry) {
  return el("div", { class: "error" },
    el("div", { text: `${label} could not be loaded. The API may be restarting.` }),
    el("button", { type: "button", onclick: retry, text: "Try again" }),
  );
}

/* ---------- age gate ---------- */

function wireNav() {
  const toggle = $("#nav-toggle");
  const nav = $("#head-nav");
  if (!toggle || !nav) return;
  const close = () => {
    nav.classList.remove("open");
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-label", "Open menu");
  };
  toggle.addEventListener("click", () => {
    const open = !nav.classList.contains("open");
    nav.classList.toggle("open", open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
  });
  nav.querySelectorAll("a").forEach((link) => link.addEventListener("click", close));
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") close(); });
  document.addEventListener("click", (ev) => {
    if (!nav.contains(ev.target) && !toggle.contains(ev.target)) close();
  });
}

function initGate() {
  const gate = $("#gate");
  const enter = $("#gate-enter");
  let allowed = false;
  try { allowed = localStorage.getItem(GATE_KEY) === "1"; } catch { allowed = false; }
  if (allowed) { gate.hidden = true; return; }
  gate.hidden = false;
  document.body.style.overflow = "hidden";
  enter.focus();
  enter.addEventListener("click", () => {
    try { localStorage.setItem(GATE_KEY, "1"); } catch { /* storage blocked */ }
    gate.hidden = true;
    document.body.style.overflow = "";
  });
  const leave = gate.querySelector("a.btn");
  const focusables = [enter, leave].filter(Boolean);
  gate.addEventListener("keydown", (ev) => {
    if (ev.key !== "Tab" || focusables.length < 2) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (ev.shiftKey && document.activeElement === first) {
      ev.preventDefault();
      last.focus();
    } else if (!ev.shiftKey && document.activeElement === last) {
      ev.preventDefault();
      first.focus();
    }
  });
}

/* ---------- status ---------- */

async function loadStatus() {
  const strip = $("#status-strip");
  try {
    const [status, models] = await Promise.all([getJSON(`${API}/status`), getJSON(`${API}/models`)]);
    const freshness = status.last_ingest
      ? Math.round((Date.now() - new Date(status.last_ingest).getTime()) / 1000)
      : null;
    const dot = $("#status-dot");
    dot.className = "status-dot";
    if (freshness === null || freshness > 21600) dot.classList.add("stale");
    $("#status-text").textContent = freshness === null ? "No data yet" : `Data live · ${ago(freshness)}`;
    const active = (models.models || []).filter((m) => m.status === "active" && m.market === "moneyline");
    const modelNode = $("#status-model");
    modelNode.textContent = active.length ? `${active.length} active` : "—";
    modelNode.title = active.map((m) => `${m.sport}: ${m.version}`).join("\n");
    $("#status-fresh").textContent = ago(freshness);
    $("#status-open").textContent = String(status.published_predictions);
    $("#status-settled").textContent = String(status.settled_predictions);
    strip.dataset.ok = "1";
  } catch {
    const dot = $("#status-dot");
    dot.className = "status-dot down";
    $("#status-text").textContent = "API unreachable";
  }
}

/* ---------- board ---------- */

function marketBlock(label, leftLabel, rightLabel, pLeft, rawLeft, high) {
  return el("div", { class: "market" },
    el("div", { class: "market-label" },
      el("span", { text: label }),
      el("span", { class: "pct", text: pct(pLeft) }),
    ),
    rail(pLeft, rawLeft, high),
    el("div", { class: "pair" },
      el("span", { class: "pair-side", title: leftLabel },
        el("span", { class: "pair-label", text: leftLabel }),
        el("b", { text: pct(pLeft) }),
      ),
      el("span", { class: "pair-side", title: rightLabel },
        el("span", { class: "pair-label", text: rightLabel }),
        el("b", { text: pct(1 - pLeft) }),
      ),
    ),
  );
}

let TAB_SEQ = 0;

function tabPanel(tabs) {
  const seq = ++TAB_SEQ;
  const list = el("div", { class: "tabs", role: "tablist" });
  const buttons = [];
  const panels = [];
  const select = (index) => {
    buttons.forEach((btn, i) => {
      btn.setAttribute("aria-selected", String(i === index));
      btn.tabIndex = i === index ? 0 : -1;
    });
    panels.forEach((panel, i) => { panel.hidden = i !== index; });
  };
  tabs.forEach((tab, i) => {
    const tabId = `tab-${seq}-${tab.id}`;
    const panelId = `panel-${seq}-${tab.id}`;
    const btn = el("button", {
      class: "tab", type: "button", role: "tab", id: tabId,
      "aria-controls": panelId, "aria-selected": "false", tabindex: "-1", text: tab.label,
    });
    btn.addEventListener("click", () => select(i));
    btn.addEventListener("keydown", (ev) => {
      if (ev.key !== "ArrowRight" && ev.key !== "ArrowLeft") return;
      ev.preventDefault();
      const next = (i + (ev.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length;
      buttons[next].focus();
      select(next);
    });
    const panel = el("div", { class: "tab-panel", role: "tabpanel", id: panelId, "aria-labelledby": tabId },
      ...tab.content);
    buttons.push(btn);
    panels.push(panel);
    list.append(btn);
  });
  select(0);
  return el("div", { class: "tabs-wrap" }, list, ...panels);
}

function scoreLine(item) {
  if (item.score_detail) return item.score_detail;
  if (item.home_score !== null && item.home_score !== undefined) return `${item.home_score}–${item.away_score}`;
  if (item.team_score !== null && item.team_score !== undefined) return `${item.team_score}–${item.opponent_score}`;
  return "—";
}

function formRows(rows, name) {
  return rows.length
    ? rows.map((f) => el("div", { class: "insight-row" },
        el("span", { text: `${f.date} · ${f.venue} v ${f.opponent}` }),
        el("b", {},
          el("span", { class: f.result === "W" ? "w" : f.result === "L" ? "l" : "", text: f.result || "—" }),
          " ",
          f.score_detail || (f.team_score !== null && f.team_score !== undefined
            ? `${f.team_score}–${f.opponent_score}`
            : ""),
        ),
      ))
    : [el("div", { class: "insight-empty", text: `No recent games for ${name}.` })];
}

function renderInsights(data) {
  const tabs = [];
  const home = data.event.home || "Home";
  const away = data.event.away || "Away";

  if (data.derived && data.derived.items && data.derived.items.length) {
    const items = data.derived.items
      .slice()
      .sort((a, b) => (b.probability ?? 0) - (a.probability ?? 0) || String(a.label).localeCompare(String(b.label)));
    tabs.push({
      id: "likelihood",
      label: "Likelihood",
      content: [
        ...items.map((item) => el("div", {
          class: `insight-row likelihood-item${item.lean_aligned ? " lean-aligned" : ""}`,
          title: item.lean_aligned ? "Aligned with the calculated lean" : null,
        },
          el("span", {},
            item.lean_aligned ? el("span", { class: "lean-dot", "aria-hidden": "true" }) : null,
            item.label,
          ),
          el("b", { text: pct(item.probability) }),
        )),
        data.derived.note ? el("p", { class: "insight-note", text: data.derived.note }) : null,
        data.derived.lean
          ? el("p", {
              class: "insight-note",
              text: `Green rows align with the calculated lean${typeof data.derived.lean_confidence === "number" ? ` (${pct(data.derived.lean_confidence)} confidence)` : ""}.`,
            })
          : null,
      ],
    });
  }

  const h2h = data.h2h || [];
  tabs.push({
    id: "h2h",
    label: "H2H",
    content: h2h.length
      ? h2h.map((m) => el("div", { class: "insight-row" },
          el("span", { text: `${m.date} · ${m.home} v ${m.away}` }),
          el("b", { text: scoreLine(m) }),
        ))
      : [el("div", { class: "insight-empty", text: "No previous meetings in the dataset." })],
  });

  tabs.push({ id: "home-form", label: `${home} form`, content: formRows((data.form && data.form.home) || [], home) });
  tabs.push({ id: "away-form", label: `${away} form`, content: formRows((data.form && data.form.away) || [], away) });

  return [tabPanel(tabs)];
}

function reasoningRows(data) {
  const wrap = el("div", { class: "reasoning" });
  const home = data.event.home || "Home";
  const away = data.event.away || "Away";
  const sport = ({ hockey: "Hockey", tennis: "Tennis", volleyball: "Volleyball", esports: "Esports" })[data.event.sport] || "Sport";
  const leanText = data.lean === "home"
    ? `${sport} reasoning leans ${home}`
    : data.lean === "away"
      ? `${sport} reasoning leans ${away}`
      : `${sport} reasoning: no clear lean`;
  wrap.append(el("p", { class: `factor-summary${data.lean ? " favoured" : ""}`, text: leanText }));
  wrap.append(el("p", { class: "insight-note", text: data.note }));
  data.sections.forEach((section, index) => {
    const checked = section.items.filter((item) => item.status !== "unavailable").length;
    const details = el("details", { class: "acc" },
      el("summary", {},
        el("span", { text: section.title }),
        el("span", { class: "acc-count", text: `${checked}/${section.items.length} checked` }),
      ),
      ...section.items.map((item) => el("div", { class: `check ${item.status}` },
        el("span", { class: "check-mark", "aria-hidden": "true", text: item.status === "clear" ? "✓" : item.status === "flag" ? "!" : "–" }),
        el("div", { class: "check-body" },
          el("div", { class: "check-label" },
            el("b", { text: item.label }),
            el("span", { class: "check-status", text: item.status === "clear" ? "checked" : item.status === "flag" ? "attention" : "not available" }),
          ),
          el("div", { class: "check-detail", text: item.detail }),
        ),
      )),
    );
    if (index === 0) details.open = true;
    wrap.append(details);
  });
  const sources = data.sources || [];
  if (sources.length) {
    const sourceDetails = el("details", { class: "acc" },
      el("summary", {},
        el("span", { text: "Source notes" }),
        el("span", { class: "acc-count", text: `${sources.length} links` }),
      ),
      el("p", { class: "insight-note", text: "Search results for this event. They are not verified checks and do not change the estimate." }),
      ...sources.filter((source) => /^https?:\/\//i.test(source.url || "")).map((source) => el("div", { class: "source" },
        el("a", {
          class: "source-link", href: source.url, target: "_blank", rel: "noopener noreferrer",
          text: source.title || source.url,
        }),
        source.snippet ? el("span", { class: "source-snippet", text: source.snippet }) : null,
      )),
    );
    sourceDetails.open = true;
    wrap.append(sourceDetails);
  }
  return [wrap];
}

function factorRows(data) {
  const wrap = el("div", { class: "reasoning" });
  const home = data.event.home || "Home";
  const away = data.event.away || "Away";
  const sport = ({ hockey: "Hockey", tennis: "Tennis", volleyball: "Volleyball", esports: "Esports" })[data.event.sport] || "Sport";
  const leanText = data.lean === "home"
    ? `${sport} factors lean ${home}`
    : data.lean === "away"
      ? `${sport} factors lean ${away}`
      : `No clear ${sport.toLowerCase()} factor lean`;
  wrap.append(el("p", { class: `factor-summary${data.lean ? " favoured" : ""}`, text: leanText }));
  wrap.append(el("p", { class: "insight-note", text: "Statistical lean, not a recommendation. The card highlight refreshes every 30 minutes; this panel is live." }));
  const items = data.sections.reduce((all, section) => all.concat(section.items || []), []);
  const available = items.filter((item) => item.status !== "unavailable").length;
  if (!available) {
    wrap.append(el("p", { class: "insight-note", text: `No factor signals are available for this ${sport.toLowerCase()} event yet. The rows below are data gaps, not neutral signals.` }));
  }
  data.sections.forEach((section, index) => {
    const checked = section.items.filter((item) => item.status !== "unavailable").length;
    const details = el("details", { class: "acc" },
      el("summary", {},
        el("span", { text: section.title }),
        el("span", { class: "acc-count", text: `${checked}/${section.items.length} available` }),
      ),
      ...section.items.map((item) => {
        const statusText = item.status === "favours_home"
          ? home
          : item.status === "favours_away"
            ? away
            : item.status === "neutral"
              ? "neutral"
              : "not available";
        const mark = item.status === "favours_home" || item.status === "favours_away" ? "→" : item.status === "neutral" ? "·" : "–";
        return el("div", { class: `check ${item.status}` },
          el("span", { class: "check-mark", "aria-hidden": "true", text: mark }),
          el("div", { class: "check-body" },
            el("div", { class: "check-label" },
              el("b", { text: item.label }),
              el("span", { class: "check-status", text: statusText }),
            ),
            el("div", { class: "check-detail", text: item.detail }),
          ),
        );
      }),
    );
    if (index === 0) details.open = true;
    wrap.append(details);
  });
  wrap.append(el("p", { class: "insight-note", text: data.note }));
  return [wrap];
}

function wireResearch(container, data, eventId) {
  if ((data.sources || []).length) return;
  const btn = el("button", { class: "details-btn source-fetch", type: "button", text: "Fetch source notes" });
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    btn.textContent = "Searching…";
    try {
      const result = await postJSON(`${API}/events/${eventId}/research`);
      if (result.provider === "cooldown") {
        btn.disabled = false;
        btn.textContent = "Try again in a few minutes";
        return;
      }
      if (result.provider === "not_published") {
        btn.disabled = false;
        btn.textContent = "No published estimate for this event";
        return;
      }
      const refreshed = await getJSON(`${API}/events/${eventId}/reasoning`);
      container.replaceChildren(...reasoningRows(refreshed));
      wireResearch(container, refreshed, eventId);
    } catch {
      btn.disabled = false;
      btn.textContent = "Could not fetch sources";
    }
  });
  container.append(btn);
}

function gameCard(event, ml, totals) {
  const homeName = displayName(event.home_name, event.home_abbrev);
  const awayName = displayName(event.away_name, event.away_abbrev);
  const home = homeName || String(event.home_abbrev || event.home_team_id).toUpperCase();
  const away = awayName || String(event.away_abbrev || event.away_team_id).toUpperCase();
  const pHome = ml.selection === "home" ? ml.probability : 1 - ml.probability;
  const rawHome = typeof ml.raw_probability === "number"
    ? (ml.selection === "home" ? ml.raw_probability : 1 - ml.raw_probability)
    : null;
  const confidence = Math.max(ml.confidence || 0, totals ? totals.confidence || 0 : 0);
  const lean = ml.lean || null;
  const leanConfidence = typeof ml.lean_confidence === "number"
    ? ml.lean_confidence
    : (typeof ml.lean_score === "number" ? Math.abs(ml.lean_score) : null);
  const leanCover = typeof ml.lean_coverage === "number" ? ml.lean_coverage : null;
  const views = [];

  const details = el("div", { class: "card-details details-panel", hidden: "" });
  const detailsBtn = el("button", {
    class: "details-btn", type: "button", "aria-expanded": "false", text: "Details",
  });
  views.push({ panel: details, button: detailsBtn, closed: "Details" });
  detailsBtn.addEventListener("click", async () => {
    const opening = activate(details, detailsBtn, "Hide details", "Details");
    if (!opening || details.dataset.loaded === "1") return;
    details.dataset.loaded = "1";
    details.replaceChildren(el("div", { class: "insight-empty", text: "Loading…" }));
    try {
      const data = await getJSON(`${API}/events/${event.event_id}/insights`);
      details.replaceChildren(...renderInsights(data));
    } catch {
      details.dataset.loaded = "";
      details.replaceChildren(el("div", { class: "insight-empty", text: "Could not load details." }));
    }
  });

  const factorsPanel = el("div", { class: "card-details factors-panel", hidden: "" });
  const factorsBtn = el("button", {
    class: "details-btn", type: "button", "aria-expanded": "false", text: "Factors",
  });
  views.push({ panel: factorsPanel, button: factorsBtn, closed: "Factors" });
  factorsBtn.addEventListener("click", async () => {
    const opening = activate(factorsPanel, factorsBtn, "Hide factors", "Factors");
    if (!opening || factorsPanel.dataset.loaded === "1") return;
    factorsPanel.dataset.loaded = "1";
    factorsPanel.replaceChildren(el("div", { class: "insight-empty", text: "Loading…" }));
    try {
      const data = await getJSON(`${API}/events/${event.event_id}/factors`);
      factorsPanel.replaceChildren(...factorRows(data));
    } catch {
      factorsPanel.dataset.loaded = "";
      factorsPanel.replaceChildren(el("div", { class: "insight-empty", text: "Could not load factors." }));
    }
  });

  const reasoning = el("div", { class: "card-details reasoning-panel", hidden: "" });
  const reasoningBtn = el("button", {
    class: "details-btn", type: "button", "aria-expanded": "false", text: "Reasoning",
  });
  views.push({ panel: reasoning, button: reasoningBtn, closed: "Reasoning" });
  const activate = (target, button, openLabel, closeLabel) => {
    const opening = target.hidden;
    for (const view of views) {
      if (view.panel !== target && !view.panel.hidden) {
        view.panel.hidden = true;
        view.button.setAttribute("aria-expanded", "false");
        view.button.textContent = view.closed;
      }
    }
    target.hidden = !opening;
    button.setAttribute("aria-expanded", String(opening));
    button.textContent = opening ? openLabel : closeLabel;
    const card = target.closest(".game-card");
    if (card) card.classList.toggle("expanded", opening);
    return opening;
  };
  reasoningBtn.addEventListener("click", async () => {
    const opening = activate(reasoning, reasoningBtn, "Hide reasoning", "Reasoning");
    if (!opening || reasoning.dataset.loaded === "1") return;
    reasoning.dataset.loaded = "1";
    reasoning.replaceChildren(el("div", { class: "insight-empty", text: "Loading…" }));
    try {
      const data = await getJSON(`${API}/events/${event.event_id}/reasoning`);
      reasoning.replaceChildren(...reasoningRows(data));
      wireResearch(reasoning, data, event.event_id);
    } catch {
      reasoning.dataset.loaded = "";
      reasoning.replaceChildren(el("div", { class: "insight-empty", text: "Could not load reasoning." }));
    }
  });

  return el("article", { class: "game-card" },
    el("div", { class: "game-meta" },
      el("span", { class: "time", text: when(event.start_time_utc) }),
      el("span", {
        text: gameLabel(event),
        title: event.sport === "esports" && event.league ? event.league : null,
      }),
    ),
    el("div", { class: "matchup" },
      el("div", { class: `team away${lean === "away" ? " favoured" : ""}`, title: `Away: ${awayName || away}` },
        event.away_abbrev ? el("span", { class: "abbr", text: String(event.away_abbrev).toUpperCase() }) : null,
        awayName ? el("span", { class: "name", text: awayName }) : null,
        !event.away_abbrev && !awayName ? el("span", { class: "name", text: away }) : null,
      ),
      el("span", { class: "versus", text: "at" }),
      el("div", { class: `team home${lean === "home" ? " favoured" : ""}`, title: `Home: ${homeName || home}` },
        homeName ? el("span", { class: "name", text: homeName }) : null,
        event.home_abbrev ? el("span", { class: "abbr", text: String(event.home_abbrev).toUpperCase() }) : null,
        !event.home_abbrev && !homeName ? el("span", { class: "name", text: home }) : null,
      ),
    ),
    marketBlock("Win estimate", away, home, 1 - pHome, typeof rawHome === "number" ? 1 - rawHome : null, false),
    totals
      ? marketBlock(
          `Total ${({ hockey: "goals", tennis: "games", volleyball: "sets", esports: "maps" })[event.sport] || "points"}${totals.line ? ` · ${totals.line}` : ""}`,
          "over", "under",
          totals.selection === "over" ? totals.probability : 1 - totals.probability,
          typeof totals.raw_probability === "number"
            ? (totals.selection === "over" ? totals.raw_probability : 1 - totals.raw_probability)
            : null,
          true,
        )
      : null,
    el("div", { class: "card-foot" },
      el("div", { class: "card-meta" },
        ml.warning ? el("span", { class: "chip warn", title: ml.warning, text: "Experimental estimate" }) : null,
        el("span", { class: `chip${confidence > 0.3 ? " warm" : ""}`, text: `confidence ${pct(confidence)}` }),
        el("span", {
          class: `chip${lean ? " lean" : ""}`,
          title: lean
            ? `${lean === "home" ? home : away}${leanConfidence !== null ? ` · ${pct(leanConfidence)} lean strength` : ""}${leanCover !== null ? ` · ${pct(leanCover)} check coverage` : ""}`
            : "No combined lean",
        },
          el("span", {
            class: "lean-name",
            text: lean
              ? `Lean: ${leanTeam(lean === "home" ? home : away, lean === "home" ? event.home_abbrev : event.away_abbrev, event.sport)}`
              : "No lean",
          }),
          lean && leanConfidence !== null ? el("b", { class: "lean-pct", text: pct(leanConfidence) }) : null,
        ),
        el("span", { class: "fresh", text: `updated ${ago(event.freshness_seconds)}` }),
      ),
      el("div", { class: "card-actions", role: "group", "aria-label": "Event views" },
        detailsBtn, factorsBtn, reasoningBtn,
      ),
    ),
    details,
    factorsPanel,
    reasoning,
  );
}

const BOARD_IDS = {
  hockey: { grid: "#board-grid", note: "#board-note", count: "#board-count", filters: "#board-filters", competition: "#board-competition", region: "#board-region", label: "Hockey" },
  tennis: { grid: "#tennis-grid", note: "#tennis-note", count: "#tennis-count", filters: "#tennis-filters", competition: "#tennis-competition", region: "#tennis-region", label: "Tennis" },
  volleyball: { grid: "#volleyball-grid", note: "#volleyball-note", count: "#volleyball-count", filters: "#volleyball-filters", competition: "#volleyball-competition", region: "#volleyball-region", label: "Volleyball" },
  esports: { grid: "#esports-grid", note: "#esports-note", count: "#esports-count", filters: "#esports-filters", competition: "#esports-competition", region: "#esports-region", label: "Esports" },
};
const BOARDS = {};

function boardState(sport) {
  try {
    const saved = JSON.parse(localStorage.getItem(`sportsprd.filters.${sport}`)) || {};
    return {
      min: saved.min ?? 0,
      sort: saved.sort ?? "time",
      competition: saved.competition ?? "",
      region: saved.region ?? "",
    };
  } catch {
    return { min: 0, sort: "time", competition: "", region: "" };
  }
}

function saveBoardState(sport, state) {
  try { localStorage.setItem(`sportsprd.filters.${sport}`, JSON.stringify(state)); } catch { /* storage blocked */ }
}

function competitionOptions(sport) {
  const state = boardState(sport);
  const competitions = BOARDS[sport]?.competitions || [];
  return competitions.filter((c) => !state.region || c.region === state.region);
}

function populateCompetitionSelect(sport) {
  const ids = BOARD_IDS[sport];
  const select = $(ids.competition);
  if (!select) return;
  const state = boardState(sport);
  const options = competitionOptions(sport);
  select.replaceChildren(
    el("option", { value: "", text: "All" }),
    ...options.map((c) =>
      el("option", { value: c.id, text: `${c.name}${c.region ? ` · ${c.region}` : ""}` }),
    ),
  );
  if (!options.some((c) => c.id === state.competition)) {
    state.competition = "";
    saveBoardState(sport, state);
  }
  select.value = state.competition;
  select.disabled = options.length === 0;
}

function populateRegionSelect(sport) {
  const select = $(BOARD_IDS[sport].region);
  if (!select) return;
  const state = boardState(sport);
  const regions = [...new Set((BOARDS[sport]?.cards || []).map((entry) => entry.event.region).filter(Boolean))].sort();
  select.replaceChildren(
    el("option", { value: "", text: "All" }),
    ...regions.map((region) => el("option", { value: region, text: region })),
  );
  if (!regions.includes(state.region)) {
    state.region = "";
    saveBoardState(sport, state);
  }
  select.value = state.region;
}

function wireBoardFilters(sport) {
  const ids = BOARD_IDS[sport];
  const bar = $(ids.filters);
  if (!bar || bar.dataset.wired === "1") return;
  bar.dataset.wired = "1";
  const state = boardState(sport);
  const sync = () => {
    bar.querySelectorAll("[data-min]").forEach((b) => {
      b.setAttribute("aria-pressed", String(Number(b.dataset.min) === Number(state.min)));
    });
    bar.querySelectorAll("[data-sort]").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.dataset.sort === state.sort));
    });
    const competition = $(ids.competition);
    const region = $(ids.region);
    if (competition) competition.value = state.competition;
    if (region) region.value = state.region;
  };
  bar.addEventListener("click", (ev) => {
    const btn = ev.target.closest("button");
    if (!btn) return;
    if (btn.dataset.min !== undefined) state.min = Number(btn.dataset.min);
    else if (btn.dataset.sort) state.sort = btn.dataset.sort;
    if (BOARDS[sport]) BOARDS[sport].visible = 24;
    saveBoardState(sport, state);
    sync();
    renderBoard(sport);
  });
  const competition = $(ids.competition);
  if (competition) {
    competition.addEventListener("change", () => {
      state.competition = competition.value;
      if (BOARDS[sport]) BOARDS[sport].visible = 24;
      saveBoardState(sport, state);
      renderBoard(sport);
    });
  }
  const region = $(ids.region);
  if (region) {
    region.addEventListener("change", () => {
      state.region = region.value;
      state.competition = "";
      if (BOARDS[sport]) BOARDS[sport].visible = 24;
      saveBoardState(sport, state);
      populateCompetitionSelect(sport);
      sync();
      renderBoard(sport);
    });
  }
  sync();
}

function renderBoard(sport) {
  const board = BOARDS[sport];
  const ids = BOARD_IDS[sport];
  if (!board) return;
  const state = boardState(sport);
  let cards = board.cards.filter((c) => (c.ml.confidence || 0) >= Number(state.min || 0));
  if (state.competition) {
    cards = cards.filter((c) => c.event.competition_id === state.competition);
  }
  if (state.region) {
    cards = cards.filter((c) => c.event.region === state.region);
  }
  cards = cards.slice().sort((a, b) =>
    state.sort === "confidence"
      ? (b.ml.confidence || 0) - (a.ml.confidence || 0)
      : new Date(a.event.start_time_utc) - new Date(b.event.start_time_utc),
  );

  board.grid.replaceChildren();
  $(ids.count).textContent = `${cards.length} of ${board.cards.length}`;

  if (!board.cards.length) {
    board.grid.append(el("div", { class: "empty" },
      `No ${ids.label} estimates currently pass the publish gate. Fixtures are re-checked every 30 minutes.`));
    return;
  }
  if (!cards.length) {
    const filtered = state.min > 0 || state.competition || state.region;
    board.grid.append(el("div", { class: "empty" },
      filtered
        ? "No estimates match these filters. Clear a filter to see the full board."
        : "No estimates at or above this confidence. Lower the filter to see the full board."));
    return;
  }

  const game = sport === "esports" ? " · esports titles" : "";
  const visible = board.visible || 24;
  $(ids.note).textContent = `${ids.label}${game} · win estimates · ${board.cards.length} upcoming · showing ${Math.min(visible, cards.length)} of ${cards.length} · green name = combined lean`;
  for (const { event, ml: m, totals: t } of cards.slice(0, visible)) {
    const fresh = m.data_freshness_seconds;
    const card = gameCard(event, m, t);
    const foot = card.querySelector(".card-foot .fresh");
    if (foot && fresh !== null) foot.textContent = `updated ${ago(fresh)}`;
    board.grid.append(card);
  }
  if (cards.length > visible) {
    const more = el("button", {
      class: "filter-btn board-more",
      type: "button",
      text: `Show ${Math.min(24, cards.length - visible)} more`,
    });
    more.addEventListener("click", () => {
      board.visible = visible + 24;
      renderBoard(sport);
    });
    board.grid.append(more);
  }
}

async function loadSportBoard(sport) {
  const ids = BOARD_IDS[sport];
  const grid = $(ids.grid);
  try {
    const [ml, totals, competitions] = await Promise.all([
      getJSON(`${API}/predictions?sport=${sport}&market=moneyline&limit=200`),
      getJSON(`${API}/predictions?sport=${sport}&market=totals&limit=200`),
      getJSON(`${API}/competitions?sport=${sport}`).catch(() => ({ competitions: [] })),
    ]);
    const byEvent = new Map();
    for (const row of ml.predictions) byEvent.set(row.event_id, { event: row, ml: row });
    for (const row of totals.predictions) {
      const entry = byEvent.get(row.event_id);
      if (entry) entry.totals = row;
    }
    const cards = [...byEvent.values()].filter((e) => e.ml);
    const cardCompetitions = new Set(cards.map((entry) => entry.event.competition_id));
    const previous = BOARDS[sport]?.visible || 24;
    BOARDS[sport] = {
      cards,
      competitions: (competitions.competitions || []).filter((c) => cardCompetitions.has(c.id)),
      grid,
      visible: previous,
    };
    populateRegionSelect(sport);
    populateCompetitionSelect(sport);
    renderBoard(sport);
  } catch {
    grid.replaceChildren(errorState(ids.label, () => loadSportBoard(sport)));
  }
}

function loadBoard() {
  const sports = ["hockey", "tennis", "volleyball", "esports"];
  sports.forEach(wireBoardFilters);
  return Promise.all(sports.map(loadSportBoard));
}

/* ---------- track record ---------- */

function tile(k, v, s) {
  return el("div", { class: "tile" },
    el("div", { class: "k", text: k }),
    el("div", { class: "v", text: v }),
    s ? el("div", { class: "s", text: s }) : null,
  );
}

function reliabilityChart(bins) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 320 250");
  svg.setAttribute("class", "cal-chart");
  svg.setAttribute("role", "img");
  const described = bins
    .filter((bin) => bin.n && bin.mean_pred !== null)
    .map((bin) => `${pct(bin.mean_pred)} predicted, ${pct(bin.observed)} observed, ${bin.n} settled`)
    .join("; ");
  const label = `Reliability diagram: predicted probability against observed frequency. ${described || "No completed estimates yet."}`;
  svg.setAttribute("aria-label", label);
  const desc = document.createElementNS(ns, "desc");
  desc.textContent = label;
  svg.append(desc);

  const m = { l: 34, r: 12, t: 12, b: 30 };
  const w = 320 - m.l - m.r;
  const h = 250 - m.t - m.b;
  const x = (v) => m.l + v * w;
  const y = (v) => m.t + (1 - v) * h;

  const axis = document.createElementNS(ns, "path");
  axis.setAttribute("d", `M${m.l},${m.t} L${m.l},${m.t + h} L${m.l + w},${m.t + h}`);
  axis.setAttribute("class", "axis");
  axis.setAttribute("fill", "none");
  svg.append(axis);

  const ideal = document.createElementNS(ns, "line");
  ideal.setAttribute("x1", x(0)); ideal.setAttribute("y1", y(0));
  ideal.setAttribute("x2", x(1)); ideal.setAttribute("y2", y(1));
  ideal.setAttribute("class", "ideal");
  svg.append(ideal);

  for (const tick of [0, 0.5, 1]) {
    const tx = document.createElementNS(ns, "text");
    tx.setAttribute("x", x(tick));
    tx.setAttribute("y", m.t + h + 14);
    tx.setAttribute("text-anchor", "middle");
    tx.textContent = `${Math.round(tick * 100)}%`;
    svg.append(tx);
    const ty = document.createElementNS(ns, "text");
    ty.setAttribute("x", m.l - 7);
    ty.setAttribute("y", y(tick) + 3);
    ty.setAttribute("text-anchor", "end");
    ty.textContent = `${Math.round(tick * 100)}%`;
    svg.append(ty);
  }

  for (const bin of bins) {
    if (!bin.n || bin.mean_pred === null) continue;
    const cx = x(bin.mean_pred);
    const cy = y(bin.observed);
    const r = Math.max(3, Math.min(9, Math.sqrt(bin.n) / 2.2));
    const dot = document.createElementNS(ns, "circle");
    dot.setAttribute("cx", cx);
    dot.setAttribute("cy", cy);
    dot.setAttribute("r", r);
    dot.setAttribute("class", "bar");
    const title = document.createElementNS(ns, "title");
    title.textContent = `predicted ${pct(bin.mean_pred)} · observed ${pct(bin.observed)} · n=${bin.n}`;
    dot.append(title);
    svg.append(dot);

    const stem = document.createElementNS(ns, "line");
    stem.setAttribute("x1", cx); stem.setAttribute("y1", y(bin.mean_pred));
    stem.setAttribute("x2", cx); stem.setAttribute("y2", cy);
    stem.setAttribute("stroke", "rgba(147,164,189,0.35)");
    stem.setAttribute("stroke-width", "1");
    svg.append(stem);
  }
  return svg;
}

async function loadRecord() {
  const tiles = $("#record-tiles");
  const chart = $("#cal-chart");
  const buckets = $("#record-buckets");
  try {
    const title = $("#record-title-filter")?.value || "";
    const recordQuery = title ? `?title=${encodeURIComponent(title)}` : "";
    const titleParam = title ? `&title=${encodeURIComponent(title)}` : "";
    const [record, calibration, models] = await Promise.all([
      getJSON(`${API}/track-record${recordQuery}`),
      getJSON(`${API}/calibration?market=moneyline${titleParam}`),
      getJSON(`${API}/models`),
    ]);
    const active = (models.models || []).find((m) => m.sport === "hockey" && m.market === "moneyline")
      || (models.models || []).find((m) => m.market === "moneyline");
    const backtest = active && active.metrics && active.metrics.test_calibrated;
    const baseline = active && active.metrics && active.metrics.baselines && active.metrics.baselines.base_rate;
    const backtestCopy = backtest
      ? `Held-out backtest: ${backtest.n} games, log loss ${fixed(backtest.log_loss)} against a ${fixed(baseline && baseline.log_loss)} base rate.`
      : "";
    const overall = record.overall || {};
    tiles.replaceChildren(
      tile("Completed estimates", overall.n ?? 0, "published, then scored"),
      tile("Accuracy", pct(overall.accuracy), "share of estimates correct"),
      tile("Log loss", fixed(overall.log_loss), "lower is better"),
      tile("Calibration error", fixed(overall.ece), "predicted vs observed"),
    );
    chart.replaceChildren(
      calibration.n
        ? reliabilityChart(calibration.bins)
        : el("div", { class: "empty" },
            el("div", { text: "No completed estimates yet — the first published events score within hours of the final result." }),
            backtestCopy ? el("div", { style: "margin-top:10px", text: backtestCopy }) : null,
          ),
    );
    const rows = (record.by_confidence || []).filter((b) => b.n);
    if (!rows.length) {
      buckets.replaceChildren(el("div", { class: "empty", text: "No settled estimates in any confidence band yet." }));
    } else {
      const table = el("table", { class: "data" },
        el("thead", {}, el("tr", {},
          el("th", { text: "Confidence" }),
          el("th", { class: "num", text: "n" }),
          el("th", { class: "num", text: "Accuracy" }),
          el("th", { class: "num", text: "Log loss" }),
        )),
        el("tbody", {}, ...rows.map((b) => el("tr", {},
          el("td", { text: b.bucket }),
          el("td", { class: "num", text: String(b.n) }),
          el("td", { class: "num", text: pct(b.accuracy) }),
          el("td", { class: "num", text: fixed(b.log_loss) }),
        ))),
      );
      buckets.replaceChildren(table);
    }
  } catch {
    tiles.replaceChildren();
    chart.replaceChildren(errorState("The track record", loadRecord));
    buckets.replaceChildren();
  }
}

/* ---------- models ---------- */

async function loadModels() {
  const grid = $("#model-grid");
  try {
    const data = await getJSON(`${API}/models`);
    grid.replaceChildren();
    if (!data.models.length) {
      grid.append(el("div", { class: "empty", text: "No active model versions registered." }));
      return;
    }
    for (const model of data.models) {
      const m = (model.metrics && model.metrics.test_calibrated) || {};
      grid.append(el("article", { class: "model-card" },
        el("h3", {}, `${model.sport[0].toUpperCase()}${model.sport.slice(1)} ${marketLabel(model.market).toLowerCase()}`,
          model.status !== "active"
            ? el("span", { class: `chip ${model.status === "challenger" ? "warm" : ""}`, style: "margin-left:8px", text: model.status })
            : null),
        el("div", { class: "ver", text: modelVersionLabel(model.version) }),
        el("div", { class: "model-metrics" },
          el("span", { text: "log loss" }), el("b", { text: fixed(m.log_loss) }),
          el("span", { text: "Brier" }), el("b", { text: fixed(m.brier) }),
          el("span", { text: "accuracy" }), el("b", { text: pct(m.accuracy) }),
          el("span", { text: "AUC" }), el("b", { text: fixed(m.auc) }),
          el("span", { text: "held-out n" }), el("b", { text: String(m.n ?? "—") }),
          el("span", { text: "trained to" }), el("b", { text: model.train_end || "—" }),
        ),
      ));
    }
  } catch {
    grid.replaceChildren(errorState("Model metadata", loadModels));
  }
}

/* ---------- coverage ---------- */

async function loadCoverage() {
  const target = $("#coverage-table");
  try {
    const data = await getJSON(`${API}/coverage`);
    const rows = data.sports || [];
    if (!rows.length) {
      target.replaceChildren(el("div", { class: "empty", text: "No events ingested yet." }));
      return;
    }
    target.replaceChildren(
      el("table", { class: "data" },
        el("thead", {}, el("tr", {},
          el("th", { text: "Sport" }),
          el("th", { class: "num", text: "Events" }),
          el("th", { class: "num", text: "Completed" }),
          el("th", { text: "First" }),
          el("th", { text: "Latest" }),
        )),
        el("tbody", {}, ...rows.map((r) => el("tr", {},
          el("td", { text: r.sport ? r.sport[0].toUpperCase() + r.sport.slice(1) : "—" }),
          el("td", { class: "num", text: String(r.events) }),
          el("td", { class: "num", text: String(r.finals ?? 0) }),
          el("td", { text: (r.first_event || "").slice(0, 10) }),
          el("td", { text: (r.last_event || "").slice(0, 10) }),
        ))),
      ),
    );
  } catch {
    target.replaceChildren(errorState("Coverage", loadCoverage));
  }
}

async function loadEvidence() {
  const target = $("#evidence-list");
  if (!target) return;
  try {
    const data = await getJSON(`${API}/evidence?limit=8`);
    if (!data.evidence.length) {
      target.replaceChildren(el("div", { class: "empty", text: "No reports linked to upcoming fixtures yet." }));
      return;
    }
    target.replaceChildren(el("ul", { class: "evidence" },
      ...data.evidence.map((item) => {
        const seconds = item.retrieved_at
          ? Math.round((Date.now() - new Date(item.retrieved_at).getTime()) / 1000)
          : null;
        return el("li", {},
          el("a", { href: item.url, target: "_blank", rel: "noopener noreferrer", text: item.title }),
          el("span", { class: "src", text: `${item.source} · ${item.linked_events} fixture${item.linked_events === 1 ? "" : "s"} · ${ago(seconds)}` }),
        );
      }),
    ));
  } catch {
    target.replaceChildren(errorState("Recent reports", loadEvidence));
  }
}

function backtestPanel(title, data, note) {
  if (!data || !data.n) {
    return el("div", { class: "panel" },
      el("div", { class: "section-head", style: "margin-bottom:10px" }, el("h2", { style: "font-size:16px", text: title })),
      el("div", { class: "empty", text: "No backtest rows yet." }),
    );
  }
  return el("div", { class: "panel" },
    el("div", { class: "section-head", style: "margin-bottom:10px" },
      el("h2", { style: "font-size:16px", text: title }),
      el("p", { class: "note", text: note }),
    ),
    el("div", { class: "model-metrics", style: "margin-bottom:14px" },
      el("span", { text: "events" }), el("b", { text: String(data.n) }),
      el("span", { text: "accuracy" }), el("b", { text: pct(data.accuracy) }),
      el("span", { text: "log loss" }), el("b", { text: fixed(data.log_loss) }),
      el("span", { text: "ECE" }), el("b", { text: fixed(data.ece) }),
    ),
    reliabilityChart(data.bins),
  );
}

async function loadBacktest() {
  const target = $("#backtest-panels");
  try {
    const [hockey, tennis, volleyball, dota, cs2, lol] = await Promise.all([
      getJSON(`${API}/backtest?sport=hockey&market=moneyline`),
      getJSON(`${API}/backtest?sport=tennis&market=moneyline`),
      getJSON(`${API}/backtest?sport=volleyball&market=moneyline`),
      getJSON(`${API}/backtest?sport=esports&market=moneyline&title=Dota%202`),
      getJSON(`${API}/backtest?sport=esports&market=moneyline&title=CS2`),
      getJSON(`${API}/backtest?sport=esports&market=moneyline&title=League%20of%20Legends`),
    ]);
    target.replaceChildren(
      backtestPanel("Hockey · win estimate", hockey, "2026 holdout · home win"),
      backtestPanel("Tennis · win estimate", tennis, "2026 holdout · player win"),
      backtestPanel("Volleyball · win estimate", volleyball, "walk-forward holdout · home win"),
      backtestPanel("Dota 2 · win estimate", dota, "walk-forward holdout · home win"),
      backtestPanel("CS2 · win estimate", cs2, "walk-forward holdout · home win"),
      backtestPanel("LoL · win estimate", lol, "walk-forward holdout · home win"),
    );
  } catch {
    target.replaceChildren(errorState("The backtest", loadBacktest));
  }
}

const openSettled = new Set();

function derivedGroups(row, items = (row.derived && row.derived.items) || []) {
  const groups = new Map();
  for (const item of items) {
    const key = item.scope === "match" ? "Match" : (item.subject || "Match");
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  }
  const homeWon = Number(row.home_score) > Number(row.away_score);
  const order = [homeWon ? row.home_name : row.away_name, homeWon ? row.away_name : row.home_name, "Match"];
  const rank = (key) => {
    const index = order.indexOf(key);
    return index === -1 ? order.length : index;
  };
  return [...groups.entries()].sort((a, b) => rank(a[0]) - rank(b[0]));
}

function renderDerived(row) {
  const derived = row.derived;
  if (!derived || !derived.items || !derived.items.length) return null;
  const items = derived.items
    .slice()
    .sort((a, b) => (b.probability ?? 0) - (a.probability ?? 0) || String(a.label).localeCompare(String(b.label)))
    .slice(0, 8);
  const assessed = items.filter((item) => item.actual !== null && item.actual !== undefined);
  const happened = assessed.filter((item) => item.actual).length;
  const confidence = typeof row.confidence === "number" ? pct(row.confidence) : "—";
  const leanName = row.lean === "home" ? row.home_name : row.lean === "away" ? row.away_name : null;
  const leanPct = typeof row.lean_confidence === "number" ? pct(row.lean_confidence) : null;
  const leanCoverPct = typeof row.lean_coverage === "number" ? pct(row.lean_coverage) : null;
  const details = el("details", { class: "derived-detail" },
    el("summary", {},
      el("span", { class: "derived-title", text: "Model-derived detail" }),
      el("span", { class: "derived-count", text: `${items.length} items · ${assessed.length} assessed · ${happened} happened` }),
    ),
    el("div", { class: "derived-meta" },
      el("span", { text: `Confidence ${confidence}` }),
      el("span", { text: leanName ? `Lean ${leanName}${leanPct ? ` · ${leanPct} strength` : ""}${leanCoverPct ? ` · ${leanCoverPct} coverage` : ""}` : "No lean" }),
    ),
    el("p", { class: "derived-note", text: derived.note || "Statistical estimates, not official stats." }),
    ...derivedGroups(row, items).map(([group, groupItems]) => el("div", { class: "derived-group" },
      el("div", { class: "derived-group-label", text: group.toUpperCase() }),
      ...groupItems
        .slice()
        .sort((a, b) => (b.probability ?? 0) - (a.probability ?? 0) || String(a.label).localeCompare(String(b.label)))
        .slice(0, 8)
        .map((item) => el("div", {
          class: `derived-item${item.lean_aligned ? " lean-aligned" : ""}`,
          title: item.lean_aligned ? "Aligned with the calculated lean" : null,
        },
          el("span", { class: "derived-label", text: item.label }),
          el("span", { class: "derived-prob", text: pct(item.probability) }),
          item.actual === null || item.actual === undefined ? null : el("span", {
            class: item.actual ? "derived-outcome happened" : "derived-outcome missed",
            text: item.actual ? "✓ happened" : "✗ did not happen",
          }),
        )),
    )),
  );
  details.open = openSettled.has(row.id);
  details.addEventListener("toggle", () => {
    if (details.open) openSettled.add(row.id);
    else openSettled.delete(row.id);
  });
  return details;
}

function likelihoodCell(row) {
  const cell = el("td", {},
    el("div", { class: "likelihoods" },
      ...row.likelihoods.map((item) => el("span", {
        class: `likelihood${item.actual ? " actual" : ""}${item.selected ? " selected" : ""}`,
      },
        el("span", { text: item.label }),
        " ",
        el("b", { text: pct(item.probability) }),
        item.selected ? el("span", { class: "pick", text: "published" }) : null,
        item.actual ? el("span", { class: "actual-mark", text: "actual" }) : null,
      )),
    ),
  );
  const derived = renderDerived(row);
  if (derived) cell.append(derived);
  return cell;
}

const settledState = {
  day: "today",
  sport: "",
  result: "all",
  limit: 100,
  offset: 0,
  total: 0,
  loaded: 0,
};

function settledRange() {
  if (settledState.day === "all") return {};
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  if (settledState.day !== "today") {
    start.setDate(start.getDate() - Number(settledState.day));
  }
  const end = new Date(start);
  end.setDate(end.getDate() + 1);
  return { start: start.toISOString(), end: end.toISOString() };
}

function scoreLabel(row) {
  if (row.sport !== "tennis") return row.score || "—";
  const detail = String(row.score_detail || "").trim();
  if (detail && !detail.startsWith("{")) return detail;
  const winner = row.outcome === "home"
    ? row.home_name
    : row.outcome === "away"
      ? row.away_name
      : null;
  return winner ? `${winner} won` : "final";
}

function settledRow(row) {
  const likelihoods = likelihoodCell(row);
  likelihoods.setAttribute("data-label", "Outcome likelihoods");
  const sport = ({ hockey: "Hockey", tennis: "Tennis", volleyball: "Volleyball", esports: "Esports" })[row.sport] || row.sport;
  return el("tr", {},
    el("td", { "data-label": "Played", text: when(row.start_time_utc) }),
    el("td", { "data-label": "Sport", text: sport }),
    el("td", { "data-label": "Event", text: `${row.away_name} at ${row.home_name}` }),
    likelihoods,
    el("td", { class: "num", "data-label": "Actual likelihood", text: pct(row.actual_probability) }),
    el("td", { class: "num", "data-label": "Score", text: scoreLabel(row) }),
    el("td", { "data-label": "Result" }, el("span", { class: `chip ${row.correct ? "ok" : "fail"}`, text: row.correct ? "matched" : "missed" })),
    el("td", { class: "num", "data-label": "Brier", text: fixed(row.brier_component, 3) }),
  );
}

function settledFooter() {
  return el("div", { class: "settled-footer" },
    el("span", { class: "settled-footer-text" }),
    el("button", { class: "filter-btn", type: "button", text: "Load more", hidden: "" }),
  );
}

function updateSettledFooter(data) {
  const target = $("#settled-table");
  const count = $("#settled-count");
  if (count) count.textContent = `${data.total ?? settledState.total} event${(data.total ?? settledState.total) === 1 ? "" : "s"}`;
  const footer = target.querySelector(".settled-footer");
  if (!footer) return;
  footer.querySelector(".settled-footer-text").textContent =
    `Showing ${settledState.loaded} of ${settledState.total}`;
  const more = footer.querySelector("button");
  more.hidden = !data.has_more;
  more.onclick = () => loadSettled(false);
}

function settledShell(summary) {
  const target = $("#settled-table");
  const summaryLine = el("p", { class: "settled-summary" },
    el("b", { text: `${summary.n ?? 0} completed` }),
    " · ",
    el("b", { text: `${summary.matched ?? 0} matched` }),
    summary.matched_avg_likelihood !== null && summary.matched_avg_likelihood !== undefined
      ? ` (avg ${pct(summary.matched_avg_likelihood)} likelihood)` : "",
    " · ",
    el("b", { text: `${summary.missed ?? 0} missed` }),
    summary.missed_avg_likelihood !== null && summary.missed_avg_likelihood !== undefined
      ? ` (avg ${pct(summary.missed_avg_likelihood)} likelihood)` : "",
  );
  const footer = settledFooter();
  target.replaceChildren(summaryLine, el("table", { class: "data" },
    el("thead", {}, el("tr", {},
      el("th", { text: "Played" }),
      el("th", { text: "Sport" }),
      el("th", { text: "Event" }),
      el("th", { text: "Outcome likelihoods" }),
      el("th", { class: "num", text: "Actual likelihood" }),
      el("th", { class: "num", text: "Score" }),
      el("th", { text: "Result" }),
      el("th", { class: "num", text: "Brier" }),
    )),
    el("tbody"),
  ), footer);
  return target.querySelector("tbody");
}

let settledRequest = 0;

async function loadSettled(reset = true) {
  const target = $("#settled-table");
  if (!target) return;
  const request = ++settledRequest;
  if (reset) {
    settledState.offset = 0;
    settledState.loaded = 0;
  }
  const params = new URLSearchParams({
    limit: String(settledState.limit),
    offset: String(settledState.offset),
  });
  if (settledState.sport) params.set("sport", settledState.sport);
  if (settledState.result !== "all") params.set("result", settledState.result);
  const range = settledRange();
  if (range.start) params.set("start", range.start);
  if (range.end) params.set("end", range.end);
  try {
    const data = await getJSON(`${API}/settled?${params.toString()}`);
    if (request !== settledRequest) return;
    const rows = data.events || [];
    settledState.total = data.total ?? 0;
    if (!rows.length && reset) {
      target.replaceChildren(el("div", { class: "empty", text: "No completed events match these filters. Try another day or clear a filter." }));
      const count = $("#settled-count");
      if (count) count.textContent = "0 events";
      return;
    }
    const tbody = reset ? settledShell(data.summary || {}) : target.querySelector("tbody");
    if (!tbody) return;
    tbody.append(...rows.map(settledRow));
    settledState.loaded += rows.length;
    settledState.offset += rows.length;
    updateSettledFooter(data);
  } catch {
    if (request === settledRequest) {
      target.replaceChildren(errorState("Completed events", () => loadSettled(true)));
    }
  }
}

function wireSettledFilters() {
  const bar = $("#settled-filters");
  if (!bar) return;
  const sync = () => {
    bar.querySelectorAll("[data-day]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.day === settledState.day));
    });
    bar.querySelectorAll("[data-result]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.result === settledState.result));
    });
    const sport = $("#settled-sport");
    if (sport) sport.value = settledState.sport;
  };
  bar.addEventListener("click", (ev) => {
    const button = ev.target.closest("button");
    if (!button) return;
    if (button.dataset.day !== undefined) settledState.day = button.dataset.day;
    else if (button.dataset.result !== undefined) settledState.result = button.dataset.result;
    else return;
    sync();
    loadSettled(true);
  });
  const sport = $("#settled-sport");
  if (sport) {
    sport.addEventListener("change", () => {
      settledState.sport = sport.value;
      loadSettled(true);
    });
  }
  sync();
}

async function loadQuality() {
  const target = $("#quality-panel");
  if (!target) return;
  try {
    const data = await getJSON(`${API}/data-quality`);
    const label = (value) => String(value)
      .replace(/_/g, " ")
      .replace(/:/g, " · ")
      .replace(/\b\w/g, (letter) => letter.toUpperCase());
    target.replaceChildren(el("table", { class: "data" },
      el("thead", {}, el("tr", {},
        el("th", { text: "Check" }),
        el("th", { text: "Status" }),
        el("th", { text: "Detail" }),
      )),
      el("tbody", {}, ...data.checks.map((c) => el("tr", {},
        el("td", { text: label(c.check) }),
        el("td", {}, el("span", { class: `chip ${c.status}`, text: c.status })),
        el("td", { text: c.detail }),
      ))),
    ));
  } catch {
    target.replaceChildren(errorState("Data quality", loadQuality));
  }
}

async function loadOps() {
  const target = $("#ops-panel");
  if (!target) return;
  try {
    const data = await getJSON(`${API}/ops`);
    const facts = Object.entries(data.facts || {});
    const compact = (value) => {
      if (value === null || value === undefined) return "—";
      if (Array.isArray(value)) return `${value.length} items`;
      if (typeof value === "object") {
        const parts = Object.entries(value).slice(0, 4).map(([key, item]) => {
          const text = item === null || item === undefined
            ? "—"
            : typeof item === "object"
              ? (Array.isArray(item) ? `${item.length} items` : "…")
              : String(item);
          return `${key.replace(/_/g, " ")} ${text}`;
        });
        return parts.join(" · ") || "—";
      }
      return String(value);
    };
    const factValue = (key, entry) => {
      if (entry.value === null || entry.value === undefined) return "—";
      if (key.endsWith("_at")) return when(entry.value);
      if (key === "data_freshness_seconds") return ago(entry.value);
      return compact(entry.value);
    };
    const factGrid = el("div", { class: "model-metrics" },
      ...facts.flatMap(([key, entry]) => [
        el("span", { text: key.replace(/_/g, " ") }),
        el("b", { text: factValue(key, entry) }),
      ]),
    );

    const queueCounts = data.queue && data.queue.counts ? data.queue.counts : {};
    const queueLine = el("div", { class: "pair" },
      ...Object.entries(queueCounts).map(([key, value]) => el("span", {}, `${key} `, el("b", { text: String(value) }))),
    );

    const clocks = data.clocks || [];
    const clockCounts = {};
    for (const clock of clocks) {
      const key = `${clock.kind} ${clock.status}`;
      clockCounts[key] = (clockCounts[key] || 0) + 1;
    }
    const breached = clocks.filter((c) => c.status === "breached").slice(0, 5);
    const clockBlock = el("div", {},
      el("div", { class: "pair" },
        ...Object.entries(clockCounts).map(([key, value]) => el("span", {}, `${key} `, el("b", { text: String(value) }))),
      ),
      breached.length
        ? el("table", { class: "data", style: "margin-top:10px" },
            el("thead", {}, el("tr", {},
              el("th", { text: "Kind" }), el("th", { text: "Subject" }), el("th", { text: "Due" }),
            )),
            el("tbody", {}, ...breached.map((c) => el("tr", {},
              el("td", { text: c.kind || "—" }),
              el("td", { text: String(c.subject || "").replace(/(moneyline|totals)$/, " · $1") }),
              el("td", { text: when(c.due_at) }),
            ))),
          )
        : null,
    );

    const runs = data.runs || [];
    const runList = runs.length
      ? el("ul", { class: "evidence" }, ...runs.map((r) => {
          const failed = (r.steps || []).filter((s) => s.status === "failed").length;
          return el("li", {},
            el("span", { text: `${r.kind} · ${when(r.started_at)}` }),
            el("span", { class: "src", text: `${r.status} · ${(r.steps || []).length} steps${failed ? ` · ${failed} failed` : ""}` }),
          );
        }))
      : el("div", { class: "empty", text: "No runs recorded yet." });

    const subq = data.subq || {};
    const subqCounts = subq.counts || {};
    const subqBlock = el("div", {},
      el("div", { class: "pair" },
        ...Object.entries(subqCounts).map(([key, value]) => el("span", {}, `${key} `, el("b", { text: String(value) }))),
        el("span", {}, "vetting queue ", el("b", { text: String((data.vetting || []).length) })),
      ),
      (subq.recent || []).length
        ? el("ul", { class: "evidence" }, ...subq.recent.slice(0, 3).map((r) => el("li", {},
            el("span", { text: `${r.decision}${r.risk ? ` · ${r.risk}` : ""} ${r.reason || ""}` }),
            el("span", { class: "src", text: `${r.latency_ms || 0}ms · ${ago(Math.round((Date.now() - new Date(r.created_at).getTime()) / 1000))}` }),
          )))
        : null,
    );

    const runpod = (data.facts && data.facts.runpod && data.facts.runpod.value) || {};
    const runpodAlerts = Array.isArray(runpod.alerts) ? runpod.alerts : [];
    const runpodBlock = el("div", {},
      el("div", { class: "pair" },
        el("span", {}, "checks ", el("b", { text: String(runpod.checks || 0) })),
        el("span", {}, "alerts ", el("b", { text: String(runpodAlerts.length) })),
        el("span", {}, "persisted ", el("b", { text: String(runpod.persisted || 0) })),
        el("span", {}, "abandoned ", el("b", { text: String(runpod.abandoned || 0) })),
        el("span", {}, "retrains ", el("b", { text: String(runpod.retraining_queued || 0) })),
      ),
      runpodAlerts.length
        ? el("ul", { class: "evidence" }, ...runpodAlerts.slice(0, 6).map((item) => el("li", {},
            el("span", { text: `${item.check} · ${item.detail}` }),
            el("span", { class: `chip ${item.status}`, text: item.status }),
          )))
        : null,
    );

    target.replaceChildren(
      el("div", { class: "ops-sub", text: "Board facts" }),
      factGrid,
      el("div", { class: "ops-sub", text: "Run Pod" }),
      runpodBlock,
      el("div", { class: "ops-sub", text: "Job queue" }),
      queueLine,
      el("div", { class: "ops-sub", text: "SubQ gate" }),
      subqBlock,
      el("div", { class: "ops-sub", text: "Open clocks" }),
      clockBlock,
      el("div", { class: "ops-sub", text: "Recent runs" }),
      runList,
    );
  } catch {
    target.replaceChildren(errorState("Operations", loadOps));
  }
}

let refreshing = false;

async function refreshAll() {
  if (refreshing) return;
  refreshing = true;
  const button = $("#refresh-data");
  if (button) {
    button.disabled = true;
    button.textContent = "Refreshing…";
  }
  try {
    await Promise.all([
      loadStatus(),
      loadBoard(),
      loadRecord(),
      loadSettled(true),
      loadBacktest(),
      loadModels(),
      loadCoverage(),
      loadQuality(),
      loadOps(),
      loadEvidence(),
    ]);
  } finally {
    refreshing = false;
    if (button) {
      button.disabled = false;
      button.textContent = "Refresh";
    }
  }
}

wireNav();
initGate();
$("#record-title-filter")?.addEventListener("change", loadRecord);
loadStatus();
loadBoard();
loadRecord();
wireSettledFilters();
loadSettled();
loadBacktest();
loadModels();
loadCoverage();
loadQuality();
loadOps();
loadEvidence();
$("#refresh-data")?.addEventListener("click", refreshAll);
setInterval(() => { if (!document.hidden) refreshAll(); }, 90000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshAll(); });
