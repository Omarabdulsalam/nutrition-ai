// Shared by every page: theme, icons, dialogs, toasts, confetti and charts.
// Loaded in <head> without "defer" so the right theme is set before anything is drawn.
(() => {
  const root = document.documentElement;
  const system = matchMedia("(prefers-color-scheme: dark)");
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch {} },
  };

  // ---------- theme: follows the device until the person picks one ----------
  const isDark = () => root.dataset.theme === "dark";
  function applyTheme() {
    root.dataset.theme = store.get("theme") || (system.matches ? "dark" : "light");
    paintTheme();
  }
  function paintTheme() {
    document.querySelector("meta[name=theme-color]")?.setAttribute("content", isDark() ? "#0d1813" : "#eef5ea");
    document.querySelectorAll("[data-theme-toggle]").forEach(b => {
      b.innerHTML = icon(isDark() ? "sun" : "moon");
      b.setAttribute("aria-label", isDark() ? "Switch to light mode" : "Switch to dark mode");
      b.title = b.getAttribute("aria-label");
    });
  }
  function toggleTheme(btn) {
    const change = () => { root.dataset.theme = isDark() ? "light" : "dark"; store.set("theme", root.dataset.theme); paintTheme(); };
    if (!document.startViewTransition || calm()) return change();
    const r = btn.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    const size = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    document.startViewTransition(change).ready.then(() => root.animate(
      { clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${size}px at ${x}px ${y}px)`] },
      { duration: 650, easing: "cubic-bezier(.22,1,.36,1)", pseudoElement: "::view-transition-new(root)" })).catch(() => {});
  }
  system.addEventListener("change", () => { if (!store.get("theme")) applyTheme(); });
  addEventListener("storage", e => { if (e.key === "theme") applyTheme(); });   // keep open tabs in step
  document.addEventListener("click", e => { const b = e.target.closest?.("[data-theme-toggle]"); if (b) toggleTheme(b); });

  // ---------- drawings ----------
  const ICONS = {
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    moon: '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z"/>',
    plate: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.5"/>',
    trend: '<path d="M3 17l6-6 4 4 8-9"/><path d="M15 6h6v6"/>',
    basket: '<path d="M3 10h18l-2 10H5L3 10Z"/><path d="M8 10l3-6M16 10l-3-6"/>',
    chat: '<path d="M21 12a8 8 0 0 1-8 8H4l2-3a8 8 0 1 1 15-5Z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-5 4-7 8-7s7 2 8 7"/>',
    users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-4 3-6 6.500-6s5.900 2 6.500 6M16 5a3.500 3.500 0 0 1 0 6.500M18 14.500c2 .7 3.200 2.500 3.500 5.500"/>',
    out: '<path d="M10 4H5v16h5M14 8l4 4-4 4M18 12H9"/>',
    check: '<path d="M5 12.500l4.500 4.500L19 7.500"/>',
    flame: '<path d="M12 3c1 4 5 5.500 5 10.500A5 5 0 0 1 7 14c0-2 1-3 2-4 .3 1.500 1 2 1.700 2C11.500 9 10.500 6 12 3Z"/>',
    drop: '<path d="M12 3c3.500 4.500 6 7.500 6 11a6 6 0 0 1-12 0c0-3.500 2.500-6.500 6-11Z"/>',
    print: '<path d="M7 8V3h10v5M7 17H4V8h16v9h-3"/><path d="M7 14h10v7H7z"/>',
    book: '<path d="M5 4h12a2 2 0 0 1 2 2v14H7a2 2 0 0 1-2-2V4Z"/><path d="M5 18a2 2 0 0 1 2-2h12"/>',
    home: '<path d="M4 11l8-7 8 7v9H4v-9Z"/><path d="M10 20v-6h4v6"/>',
    back: '<path d="M15 5l-7 7 7 7"/>', plus: '<path d="M12 5v14M5 12h14"/>', minus: '<path d="M5 12h14"/>',
    down: '<path d="M6 9l6 6 6-6"/>', up: '<path d="M12 19V5M6 11l6-6 6 6"/>',
    bot: '<rect x="4" y="8" width="16" height="11" rx="4"/><path d="M12 8V4M9 13v1M15 13v1M1.500 12v3M22.500 12v3"/>',
    calendar: '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M8 3v4M16 3v4"/>',
    gear: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    swap: '<path d="M4 8h14l-4-4M20 16H6l4 4"/>', copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V4H4v12h4"/>',
    phone: '<path d="M5 4h4l2 5-2.500 1.500a11 11 0 0 0 5 5L15 13l5 2v4a1 1 0 0 1-1 1A15 15 0 0 1 4 5a1 1 0 0 1 1-1Z"/>',
    save: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>', send: '<path d="M21 3 3 10l7 3 3 7 8-17ZM10 13l5-5"/>',
    lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  };
  const icon = name => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ""}</svg>`;

  const FOOD = {
    lemon: '<ellipse cx="32" cy="32" rx="25" ry="20" fill="#f5c62c"/><ellipse cx="32" cy="32" rx="20" ry="15.500" fill="#fff3b8"/><g fill="#f9d95b"><path d="M31 30 17 25q5-6 14-7ZM33 30V18q9 1 14 7ZM31 34 17 39q5 6 14 7ZM33 34v12q9-1 14-7Z"/><path d="M29 32 15 37q-2-5 0-10ZM35 32l14 5q2-5 0-10Z"/></g>',
    tomato: '<circle cx="32" cy="36" r="22" fill="#e2483d"/><path d="M18 30q4-9 12-10" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="4" stroke-linecap="round"/><path d="M32 20 20 13l9 1 3-9 3 9 9-1-12 7Z" fill="#2f8f4e"/>',
    leaf: '<path d="M8 56C4 26 24 6 58 6c2 34-18 54-48 50Z" fill="#3fa65f"/><path d="M8 58C20 40 32 28 46 18M24 40V26M33 31l14 1M20 45l15 2" fill="none" stroke="#1c6d3b" stroke-width="3" stroke-linecap="round"/>',
    pom: '<path d="M25 14 22 4l7 4 3-5 3 5 7-4-3 10Z" fill="#9d1f40"/><circle cx="32" cy="36" r="23" fill="#bf2f52"/><path d="M32 22c10 0 15 6 15 14S42 51 32 51 17 44 17 36s5-14 15-14Z" fill="#ffe3d6"/><g fill="#e0476b"><circle cx="26" cy="31" r="3.600"/><circle cx="35" cy="29" r="3.600"/><circle cx="41" cy="36" r="3.600"/><circle cx="31" cy="38" r="3.600"/><circle cx="23" cy="40" r="3.600"/><circle cx="37" cy="44" r="3.600"/></g>',
    olive: '<path d="M30 8c12-6 22-4 28 2-8 6-18 6-28-2Z" fill="#3fa65f"/><ellipse cx="28" cy="38" rx="17" ry="21" fill="#7d8f33" transform="rotate(18 28 38)"/><circle cx="35" cy="24" r="4.500" fill="#c9402f"/><path d="M17 34q1-8 7-11" fill="none" stroke="#fff" stroke-opacity=".5" stroke-width="3.500" stroke-linecap="round"/>',
    carrot: '<path d="M44 18c6 6 3 13-4 19L12 58c-4 3-8-1-5-5l20-29c5-7 11-12 17-6Z" fill="#f08a2c"/><path d="M30 28l6 5M22 38l6 5M36 22l4 3" fill="none" stroke="#c9600f" stroke-width="2.500" stroke-linecap="round"/><path d="M43 20c-3-8 0-14 5-16 0 5 1 7 1 7s4-5 10-4c0 5-3 7-3 7s5 0 6 4c-5 5-12 6-19 2Z" fill="#3fa65f"/>',
    eggplant: '<path d="M44 16c10 12 6 38-18 42C8 60 2 44 14 35c10-7 14-9 18-20Z" fill="#5b3a82"/><path d="M28 18c2-8 8-12 13-9l6-6 4 4-6 6c3 5-1 11-6 13-2-4-6-7-11-8Z" fill="#3fa65f"/><path d="M15 44q2-5 8-8" fill="none" stroke="#fff" stroke-opacity=".5" stroke-width="3.500" stroke-linecap="round"/>',
  };
  const food = (name, cls = "food") => `<svg class="${cls}" viewBox="0 0 64 64" aria-hidden="true">${FOOD[name]}</svg>`;

  // ---------- helpers ----------
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
  // Amounts like "1½" must keep their order inside Arabic text (invisible direction marks around the number)
  const ltr = s => String(s ?? "").replace(/\d+½/g, "\u2066$&\u2069");
  const qty = s => esc(ltr(s));
  // the person's own calendar date, not the UTC one
  const today = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const day = (iso, opts = { day: "numeric", month: "short" }) => new Date(iso + "T12:00").toLocaleDateString(undefined, opts);

  async function api(path, opts = {}) {
    let r;
    try {
      r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts,
        body: opts.body ? JSON.stringify(opts.body) : undefined });
    } catch { throw new Error("No connection. Check your internet and try again."); }
    if (r.status === 401) { location.href = "/login"; throw new Error("Please log in."); }
    if (r.status === 204) return null;
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(data.error || `Request failed (${r.status})`), { data });
    return data;
  }
  async function logout() { await api("/api/auth/logout", { method: "POST", body: {} }).catch(() => {}); location.href = "/login"; }

  function toast(msg, bad = false) {
    let box = document.getElementById("toasts");
    if (!box) { box = document.createElement("div"); box.id = "toasts"; box.setAttribute("role", "status"); document.body.append(box); }
    const t = document.createElement("div");
    t.className = "toast" + (bad ? " bad" : ""); t.textContent = msg;
    box.append(t); setTimeout(() => t.remove(), bad ? 5000 : 2600);
  }

  function control(f) {
    const base = `name="${f.name}" ${f.attrs || ""} ${f.optional ? "" : "required"}`;
    if (f.type === "textarea") return `<textarea ${base}>${esc(f.value ?? "")}</textarea>`;
    if (f.type === "select") return `<select ${base}>${f.options.map(([v, l]) =>
      `<option value="${esc(v)}" ${String(v) === String(f.value ?? "") ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    return `<input ${base} type="${f.type || "text"}" value="${esc(f.value ?? "")}" placeholder="${esc(f.placeholder || "")}" />`;
  }

  // A small form or question. Resolves to the field values, null if cancelled, or { remove: true } for the extra button.
  function ask({ title, text = "", ok = "OK", danger = false, fields = [], remove = "" }) {
    return new Promise(resolve => {
      const d = document.createElement("dialog");
      d.innerHTML = `<form method="dialog"><h2>${esc(title)}</h2>${text ? `<p>${esc(text)}</p>` : ""}
        ${fields.map(f => `<label>${esc(f.label)}${control(f)}</label>`).join("")}
        <div class="row">${remove ? `<button type="button" class="danger" data-remove>${esc(remove)}</button><span class="sp"></span>` : ""}
          <button type="button" data-cancel>Cancel</button>
          <button value="ok" class="${danger ? "danger" : "primary"}">${esc(ok)}</button></div></form>`;
      d.querySelector("[data-cancel]").onclick = () => d.close("");
      if (remove) d.querySelector("[data-remove]").onclick = () => d.close("remove");
      d.onclose = () => {
        resolve(d.returnValue === "ok" ? Object.fromEntries(new FormData(d.querySelector("form")))
          : d.returnValue === "remove" ? { remove: true } : null);
        d.remove();
      };
      document.body.append(d); d.showModal();
    });
  }

  function countUp(el, to) {
    const from = +el.dataset.n || 0; el.dataset.n = to;
    if (calm() || from === to) { el.textContent = Math.round(to).toLocaleString(); return; }
    const start = performance.now();
    (function step(now) {
      if (+el.dataset.n !== to) return;                 // a newer count took over
      const p = Math.min(1, Math.max(0, (now - start) / 700)), v = from + (to - from) * (1 - (1 - p) ** 3);
      el.textContent = Math.round(v).toLocaleString();
      if (p < 1) requestAnimationFrame(step);
    })(start);
  }

  function confetti() {
    if (calm() || document.querySelector("canvas.confetti")) return;
    const c = document.createElement("canvas"), g = c.getContext("2d"), k = Math.min(devicePixelRatio || 1, 2);
    c.className = "confetti"; c.width = innerWidth * k; c.height = innerHeight * k; document.body.append(c); g.scale(k, k);
    const colors = ["#f5c62c", "#bf2f52", "#3fa65f", "#e2483d", "#7d8f33"];
    const bits = Array.from({ length: 90 }, (_, i) => ({ x: innerWidth / 2, y: innerHeight * .45, vx: (Math.random() - .5) * 17,
      vy: -Math.random() * 15 - 4, r: Math.random() * 6, s: 5 + Math.random() * 6, c: colors[i % 5], leaf: i % 2 }));
    const start = performance.now();
    (function frame(now) {
      const age = (now - start) / 2200;
      if (age >= 1) return c.remove();
      g.clearRect(0, 0, innerWidth, innerHeight); g.globalAlpha = Math.min(1, (1 - age) * 2);
      for (const b of bits) {
        b.x += b.vx; b.y += b.vy; b.vy += .42; b.vx *= .985; b.r += .12;
        g.save(); g.translate(b.x, b.y); g.rotate(b.r); g.fillStyle = b.c; g.beginPath();
        if (b.leaf) g.ellipse(0, 0, b.s, b.s * .45, 0, 0, 7); else g.arc(0, 0, b.s * .5, 0, 7);
        g.fill(); g.restore();
      }
      requestAnimationFrame(frame);
    })(start);
  }

  // ---------- charts ----------
  // Weight over time: x is the real date, so gaps between weigh-ins look like gaps.
  function weightChart(el, rows, animate = true) {
    if (!rows.length) { el.innerHTML = ""; return; }
    const W = Math.max(280, el.clientWidth || 600), H = 220, L = 42, R = 62, T = 16, B = 30;
    const time = r => new Date(r.date + "T12:00").getTime();
    const t0 = time(rows[0]), t1 = time(rows.at(-1)), kgs = rows.map(r => r.kg);
    const span = Math.max(2, Math.max(...kgs) - Math.min(...kgs));
    const step = [.5, 1, 2, 5, 10, 20, 50, 100].find(s => span / s <= 4) || 100;
    let lo = Math.floor(Math.min(...kgs) / step) * step, hi = Math.ceil(Math.max(...kgs) / step) * step;
    if (hi === lo) { lo -= step; hi += step; }
    const x = r => t1 === t0 ? L + (W - L - R) / 2 : L + (time(r) - t0) / (t1 - t0) * (W - L - R);
    const y = kg => T + (hi - kg) / (hi - lo) * (H - T - B);
    const pts = rows.map(r => [x(r), y(r.kg)]), last = pts.at(-1);
    const path = "M" + pts.map(p => p.map(n => n.toFixed(1)).join(",")).join("L");
    let grid = "";
    for (let v = lo; v <= hi + 1e-9; v += step) grid += `<line class="grid-line" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/>
      <text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${+v.toFixed(1)}</text>`;
    el.className = "chart";
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" tabindex="0" aria-label="Weight from ${rows[0].kg} kg on ${day(rows[0].date)} to ${rows.at(-1).kg} kg on ${day(rows.at(-1).date)}. Use the arrow keys to read each value.">
      ${grid}
      ${rows.length > 1 ? `<path class="area" d="${path}L${last[0]},${H - B}L${pts[0][0]},${H - B}Z"/>
        <path class="line ${animate ? "draw" : ""}" pathLength="1" d="${path}"/>
        <text x="${pts[0][0]}" y="${H - 8}">${esc(day(rows[0].date))}</text>` : ""}
      <text x="${last[0]}" y="${H - 8}" text-anchor="${rows.length > 1 ? "end" : "middle"}">${esc(day(rows.at(-1).date))}</text>
      <line class="cross" y1="${T}" y2="${H - B}" visibility="hidden"/>
      <circle class="dot" cx="${last[0]}" cy="${last[1]}" r="5"/>
      <circle class="dot hover" r="5" visibility="hidden"/>
      <text class="end" x="${last[0] + 10}" y="${last[1] + 4}">${rows.at(-1).kg} kg</text></svg><div class="tip" hidden></div>`;
    const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), cross = el.querySelector(".cross"), dot = el.querySelector(".hover");
    let at = rows.length - 1;
    const hide = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); };
    const show = i => {
      at = i; const [px, py] = pts[i], k = svg.clientWidth / W;
      cross.setAttribute("x1", px); cross.setAttribute("x2", px); dot.setAttribute("cx", px); dot.setAttribute("cy", py);
      cross.setAttribute("visibility", "visible"); dot.setAttribute("visibility", "visible");
      showTip(tip, `${rows[i].kg} kg`, day(rows[i].date, { day: "numeric", month: "short", year: "numeric" }), px * k, py * k - 12, el.clientWidth);
    };
    svg.onpointermove = svg.onpointerdown = e => {
      const px = (e.clientX - svg.getBoundingClientRect().left) * W / svg.clientWidth;
      show(pts.reduce((best, p, i) => Math.abs(p[0] - px) < Math.abs(pts[best][0] - px) ? i : best, 0));
    };
    svg.onpointerleave = svg.onblur = hide;
    svg.onfocus = () => show(at);
    svg.onkeydown = e => {
      const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (move) { e.preventDefault(); show(Math.min(rows.length - 1, Math.max(0, at + move))); }
    };
  }

  function showTip(tip, value, label, x, y, width) {
    tip.replaceChildren(Object.assign(document.createElement("b"), { textContent: value }), document.createTextNode(label));
    tip.hidden = false;
    const half = tip.offsetWidth / 2;
    tip.style.left = Math.max(half, Math.min(width - half, x)) + "px";
    tip.style.top = y + "px";       // may rise above the chart, so it never covers the point
  }

  // The last 14 days: how many of the day's meals were ticked off.
  function fortnight(el, days) {
    el.innerHTML = `<div class="fortnight">${days.map(d => `<button type="button" class="flat"
        aria-label="${esc(day(d.date))}: ${d.total ? `${d.done} of ${d.total} meals` : "no meals tracked"}, ${d.water} glasses of water">
        <span class="col">${d.done ? `<i style="height:${d.done / d.total * 100}%"></i>` : ""}</span>
        <span>${new Date(d.date + "T12:00").getDate()}</span></button>`).join("")}<div class="tip" hidden></div></div>`;
    const box = el.firstElementChild, tip = box.querySelector(".tip");
    box.querySelectorAll("button").forEach((b, i) => {
      const d = days[i];
      b.onpointerenter = b.onfocus = () => showTip(tip, d.total ? `${d.done} of ${d.total} meals` : "No meals tracked",
        `${day(d.date)} · ${d.water} glasses of water`, b.offsetLeft + b.offsetWidth / 2, 0, box.clientWidth);
      b.onpointerleave = b.onblur = () => { tip.hidden = true; };
    });
  }

  // Simple columns, one per day: rows = [{ date, value, label }]
  function columns(el, rows) {
    const top = Math.max(1, ...rows.map(r => r.value)), peak = rows.findLastIndex(r => r.value === top);
    el.innerHTML = `<div class="fortnight">${rows.map((r, i) => `<button type="button" class="flat" aria-label="${esc(day(r.date))}: ${esc(r.label)}">
        <span class="cap">${i === peak && r.value ? r.value : ""}</span>
        <span class="col bare">${r.value ? `<i style="height:${r.value / top * 100}%"></i>` : ""}</span>
        <span>${new Date(r.date + "T12:00").getDate()}</span></button>`).join("")}<div class="tip" hidden></div></div>`;
    const box = el.firstElementChild, tip = box.querySelector(".tip");
    box.querySelectorAll("button").forEach((b, i) => {
      b.onpointerenter = b.onfocus = () => showTip(tip, rows[i].label, day(rows[i].date), b.offsetLeft + b.offsetWidth / 2, 0, box.clientWidth);
      b.onpointerleave = b.onblur = () => { tip.hidden = true; };
    });
  }

  window.UI = { ltr, qty, columns, icon, food, esc, today, day, api, logout, toast, ask, countUp, confetti, weightChart, fortnight, store, calm };
  applyTheme();
  document.addEventListener("DOMContentLoaded", () => {
    paintTheme();
    document.querySelectorAll("[data-icon]").forEach(e => e.insertAdjacentHTML("afterbegin", icon(e.dataset.icon)));
  });
})();
