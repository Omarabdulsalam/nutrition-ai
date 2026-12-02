// The small chat window in the corner, with two choices:
//   clients:      Chatbot | My nutritionist (the same conversation as their Questions page)
//   nutritionist: Chatbot | Client questions (an inbox with replies)
// Chatbot conversations live only in this open page: they are never saved.
UI.chatWidget = opts => {
  const { icon, food, esc, api, toast } = UI;
  const admin = opts.role === "admin";
  const people = admin ? "Client questions" : "My nutritionist";
  const root = document.createElement("div");
  root.id = "helper";
  root.innerHTML = `
    <button class="launch primary" aria-expanded="false" aria-controls="helperPanel" aria-label="Open chat">${food("olive")}<span class="n"></span></button>
    <section class="panel" id="helperPanel" aria-label="Chat" hidden>
      <div class="head"><div class="pickone" role="group" aria-label="Who do you want to ask?">
          <button type="button" data-pane="bot" aria-pressed="true">${icon("bot")} Chatbot</button>
          <button type="button" data-pane="human" aria-pressed="false">${icon("chat")} ${people}<span class="n"></span></button></div>
        <button type="button" class="icon shut" aria-label="Close chat">${icon("down")}</button></div>
      <div class="pane" data-for="bot">
        <div class="log" aria-live="polite"></div>
        <form class="send"><textarea rows="1" maxlength="500" dir="auto" placeholder="${admin ? "Ask about your clinic…" : "Ask about your plan…"}" aria-label="Ask the chatbot"></textarea>
          <button class="primary icon" aria-label="Send">${icon("up")}</button></form>
      </div>
      <div class="pane" data-for="human" hidden></div>
    </section>`;
  document.body.append(root);
  const $ = s => root.querySelector(s);
  const panel = $(".panel"), launch = $(".launch"), log = $(".log"), human = $('[data-for="human"]');
  const botForm = $('[data-for="bot"] form'), botText = botForm.querySelector("textarea");
  let pane = "bot", busy = false, thread = null, count = null, replies = null, turn = 0;

  // ---------- open, close, switch ----------
  function open(which) {
    panel.hidden = false; launch.setAttribute("aria-expanded", "true"); root.classList.add("open");
    show(which || pane);
  }
  function close() {
    panel.hidden = true; launch.setAttribute("aria-expanded", "false"); root.classList.remove("open"); launch.focus();
  }
  function show(which) {
    pane = which;
    root.querySelectorAll("[data-pane]").forEach(b => b.setAttribute("aria-pressed", b.dataset.pane === which));
    root.querySelectorAll("[data-for]").forEach(p => p.hidden = p.dataset.for !== which);
    if (which === "bot") {
      if (!log.childElementCount) ask("hello", true);
      if (matchMedia("(pointer:fine)").matches) botText.focus();
    } else loadHuman();
  }
  launch.onclick = () => open();
  $(".shut").onclick = close;
  root.querySelectorAll("[data-pane]").forEach(b => b.onclick = () => show(b.dataset.pane));
  root.addEventListener("keydown", e => {
    if (e.key === "Escape" && !panel.hidden) { e.stopPropagation(); close(); }
    // Enter sends on computers; Shift+Enter starts a new line
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.target.matches("textarea") && matchMedia("(pointer:fine)").matches) {
      e.preventDefault(); e.target.form.requestSubmit();
    }
  });

  // ---------- chatbot ----------
  function bubble(cls, text) {
    const b = document.createElement("div");
    b.className = `msg new ${cls}`; b.dir = "auto"; b.textContent = text;
    log.append(b);
    return b;
  }
  const button = (text, cls, onclick) => Object.assign(document.createElement("button"), { type: "button", textContent: text, className: cls, onclick });

  async function ask(text, quiet = false) {
    if (busy) return;
    busy = true;
    log.querySelectorAll(".chips").forEach(c => c.remove());      // old suggestions
    if (!quiet) bubble("mine", text);
    const dots = bubble("theirs typing", "");
    dots.innerHTML = "<i></i><i></i><i></i>"; dots.setAttribute("aria-label", "Thinking");
    log.scrollTop = log.scrollHeight;
    let a;
    try {
      const now = new Date(), time = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
      a = await api(admin ? "/api/assistant" : "/api/my/assistant", { method: "POST", body: { text, date: UI.today(), time, ...opts.context() } });
    } catch (e) { a = { text: e.message, rows: [], suggest: quiet ? [] : [text], links: [] }; }
    dots.remove(); busy = false;
    const b = bubble("theirs", a.text);
    if (a.rows.length) {
      const ul = document.createElement("ul");
      ul.append(...a.rows.map(r => Object.assign(document.createElement("li"), { textContent: UI.ltr(r), dir: "auto" })));
      b.append(ul);
    }
    const acts = document.createElement("div");
    acts.className = "acts";
    a.links.forEach(l => acts.append(l.url ? Object.assign(document.createElement("a"), { className: "btn", href: l.url, textContent: l.label })
      : button(l.label, "", () => { if (matchMedia("(max-width:700px)").matches) close(); opts.open(l); })));
    if (a.forward && !quiet) {
      const send = button("Send to my nutritionist", "primary", async () => {
        send.disabled = true;
        try {
          opts.onMessages(await api("/api/my/messages", { method: "POST", body: { text } }));
          count = null; send.textContent = "Sent";
          bubble("theirs", `Sent. The answer will appear under "${people}".`); log.scrollTop = log.scrollHeight;
        } catch (e) { toast(e.message, true); send.disabled = false; }
      });
      acts.append(send);
    }
    if (acts.childElementCount) b.append(acts);
    if (a.suggest.length) {
      const chips = document.createElement("div");
      chips.className = "chips";
      chips.append(...a.suggest.map(s => button(s, "", () => ask(s))));
      log.append(chips);
    }
    // long answers: show their beginning, not their end
    log.scrollTop = Math.min(log.scrollHeight, b.offsetTop - log.offsetTop - 60);
  }
  botForm.onsubmit = e => {
    e.preventDefault();
    const text = botText.value.trim();
    if (text && !busy) { botText.value = ""; ask(text); }
  };

  // ---------- people ----------
  const when = iso => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
  function paint(msgs, name) {
    const box = human.querySelector(".log");
    if (!box || count === msgs.length) return;
    const seen = count ?? msgs.length, mine = admin ? "admin" : "client";
    box.innerHTML = msgs.length ? msgs.map((m, i) => `<div class="msg ${m.sender === mine ? "mine" : "theirs"} ${i >= seen ? "new" : ""}" dir="auto">${esc(m.text)}<small>${
      m.sender === mine ? "You" : esc(name)} · ${when(m.created)}</small></div>`).join("")
      : `<div class="empty"><p>${admin ? "No messages yet. Write the first one." : "Ask your nutritionist anything. Their answer will appear here."}</p></div>`;
    count = msgs.length; box.scrollTop = box.scrollHeight;
  }
  function composer(placeholder, limit, url, name) {
    human.insertAdjacentHTML("beforeend", `<div class="log" aria-live="polite"></div><div class="chips saved"></div>
      <form class="send"><textarea rows="1" maxlength="${limit}" dir="auto" placeholder="${placeholder}" aria-label="${placeholder}"></textarea>
        <button class="primary icon" aria-label="Send">${icon("up")}</button></form>`);
    count = null;
    const form = human.querySelector("form"), box = form.querySelector("textarea"), btn = form.querySelector("button");
    form.onsubmit = async e => {
      e.preventDefault();
      const text = box.value.trim(); if (!text || btn.disabled) return;
      btn.disabled = true;
      try {
        const msgs = await api(url, { method: "POST", body: { text } });
        box.value = ""; opts.onMessages(msgs, thread?.id);
        if (form.isConnected) paint(msgs, name);
      } catch (err) { toast(err.message, true); } finally { btn.disabled = false; }
    };
    return box;
  }

  async function loadHuman() {
    const mine = ++turn;
    try {
      if (!admin) {
        if (!human.querySelector("form")) composer("Write your question…", 2000, "/api/my/messages");
        const msgs = await api("/api/my/messages");
        paint(msgs, "Nutritionist"); opts.onMessages(msgs);
      } else if (thread) {
        const msgs = await api(`/api/clients/${thread.id}/messages`);
        if (mine === turn && thread) { paint(msgs, thread.name); opts.onMessages(msgs, thread.id); }
      } else {
        const rows = await api("/api/inbox");
        if (mine !== turn || thread) return;
        const others = opts.clients();
        human.innerHTML = `<div class="log inbox">${rows.length ? rows.map(r => `<button type="button" class="person flat" data-id="${r.id}">
            <span class="who"><b dir="auto">${esc(r.name)}</b><small dir="auto">${r.sender === "admin" ? "You: " : ""}${esc(r.text)}</small></span>
            ${r.unread ? `<span class="badge">${r.unread}</span>` : ""}</button>`).join("") : `<div class="empty"><p>No questions yet.</p></div>`}</div>
          <div class="send"><select aria-label="Write to a client"><option value="">Write to another client…</option>${others.map(c =>
            `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select></div>`;
        const start = id => { const c = others.find(x => x.id === id) || rows.find(x => x.id === id); if (c) openThread(c); };
        human.querySelectorAll("[data-id]").forEach(b => b.onclick = () => start(+b.dataset.id));
        human.querySelector("select").onchange = e => start(+e.target.value);
      }
    } catch (e) { if (mine === turn) toast(e.message, true); }
  }

  async function openThread(c) {
    thread = { id: c.id, name: c.name };
    human.innerHTML = `<div class="threadhead"><button type="button" class="back2">${icon("back")} Inbox</button>
      <button type="button" class="goto" dir="auto">${esc(c.name)}</button></div>`;
    human.querySelector(".back2").onclick = () => { thread = null; loadHuman(); };
    human.querySelector(".goto").onclick = () => { if (matchMedia("(max-width:700px)").matches) close(); opts.open({ client_id: c.id, tab: "progress" }); };
    const box = composer("Write your answer…", 4000, `/api/clients/${c.id}/messages`, c.name);
    loadHuman();
    try { replies = await api("/api/replies"); } catch { replies ??= []; }
    if (thread?.id !== c.id) return;
    human.querySelector(".saved").append(...replies.slice(0, 6).map(r => {
      const b = button(r.length > 34 ? r.slice(0, 32) + "…" : r, "", () => { box.value = r; box.focus(); });
      b.title = r; return b;
    }));
  }

  // new messages appear while the conversation is open
  setInterval(() => { if (!document.hidden && !panel.hidden && pane === "human" && (!admin || thread)) loadHuman(); }, 15000);

  return {
    open, close,
    setUnread(n) {
      root.querySelectorAll(".n").forEach(e => e.innerHTML = n ? `<span class="badge">${n}</span>` : "");
      launch.setAttribute("aria-label", n ? `Open chat, ${n} unread` : "Open chat");
    },
  };
};
