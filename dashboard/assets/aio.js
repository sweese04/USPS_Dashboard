/* The pop-up AI chat on every page (dashboard/ai_chat.py), in the browser.
 *
 * - The button opens and closes the panel (remembered for the tab); Escape closes it. Closing never stops a task: it runs
 *   on the server, and the button shows a dot when an answer arrives while the panel is closed.
 * - Enter sends (Shift+Enter starts a new line); a suggestion puts its text in the box; a follow-up under a reply
 *   (.ai-follow, picked by the server from the tools that ran) is sent at once, as if typed.
 * - `cxai.request` (a Dash clientside function) packs the question with what the user is looking at: the page, its tab,
 *   the tables picked on it (the pickers' session storage), the title of the graph shown big on a Graphs tab, and on the
 *   viewer the report and the page showing in PDF.js. The server treats all of it as untrusted and checks it
 *   (ai_chat.read_context).
 * Dash loads every asset on every page; everything here acts only on the pop-up's own elements (#aio...).
 */
(function () {
  const OPEN_KEY = "cx-aio-open";
  const PICKS = ["tables-table", "compare-table", "fi-table"];

  function panel() { return document.getElementById("aio-panel"); }
  function root() { return document.getElementById("aio"); }

  function setOpen(open) {
    const box = root();
    const toggle = document.getElementById("aio-toggle");
    if (!box || !toggle) return;
    box.classList.toggle("is-open", open);
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    try { sessionStorage.setItem(OPEN_KEY, open ? "1" : ""); } catch (e) { /* private mode: not remembered */ }
    if (open) {
      box.classList.remove("has-news");
      const input = document.getElementById("aio-input");
      if (input) setTimeout(() => input.focus(), 50);
      scrollLog();
    }
  }

  function scrollLog() {
    const log = document.getElementById("aio-log");
    if (log) log.scrollTop = log.scrollHeight;
  }

  function setValue(box, text) {
    // A React-controlled textarea: set it through the native setter so Dash sees the change.
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
    setter.call(box, text);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  }

  document.addEventListener("click", (event) => {
    if (event.target.closest("#aio-toggle")) {
      setOpen(!(root() && root().classList.contains("is-open")));
      return;
    }
    if (event.target.closest("#aio-close")) {
      setOpen(false);
      return;
    }
    const tip = event.target.closest(".aio-tip");
    const box = document.getElementById("aio-input");
    if (tip && box) {
      setValue(box, tip.dataset.tip || tip.textContent);
      box.focus();
      return;
    }
    const follow = event.target.closest("#aio-log .ai-follow");
    const send = document.getElementById("aio-send");
    if (follow && box && send && !send.disabled) {
      setValue(box, follow.dataset.tip || follow.textContent);
      setTimeout(() => send.click(), 60); // after Dash has the value
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && root() && root().classList.contains("is-open") && panel() && panel().contains(event.target)) {
      setOpen(false);
      document.getElementById("aio-toggle")?.focus();
      return;
    }
    if (event.target.id !== "aio-input" || event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    const send = document.getElementById("aio-send");
    if (send && !send.disabled) setTimeout(() => send.click(), 60); // after Dash has the typed value
  });

  // Keep the log scrolled to the newest message; mark the button when an answer lands while the panel is closed.
  let lastSize = 0;
  let restored = false;
  new MutationObserver(() => {
    const box = root();
    if (box && !restored) {
      restored = true;
      let open = false;
      try { open = sessionStorage.getItem(OPEN_KEY) === "1"; } catch (e) { /* ignore */ }
      if (open) setOpen(true);
    }
    const log = document.getElementById("aio-log");
    if (!log) return;
    const size = log.scrollHeight;
    if (size !== lastSize) {
      if (lastSize && box && !box.classList.contains("is-open") && log.querySelector(".ai-row:last-child .chat-markdown")) {
        box.classList.add("has-news");
      }
      lastSize = size;
      log.scrollTop = size;
    }
  }).observe(document.documentElement, { childList: true, subtree: true });

  function stored(key) {
    try {
      const raw = sessionStorage.getItem(key);
      const value = raw ? JSON.parse(raw) : null;
      return typeof value === "string" ? value.slice(0, 200) : null;
    } catch (e) { return null; }
  }

  function viewerPage() {
    // The report open in the viewer and the page PDF.js shows now (the same-origin frame), else the page in the address.
    if (window.location.pathname !== "/viewer") return null;
    const params = new URLSearchParams(window.location.search);
    const out = {};
    ["doc", "pub"].forEach((key) => { const value = params.get(key); if (value) out[key] = value.slice(0, 64); });
    let page = parseInt(params.get("page") || "1", 10) || 1;
    try {
      const frame = document.querySelector('iframe.pdf-frame');
      const app = frame && frame.contentWindow && frame.contentWindow.PDFViewerApplication;
      if (app && app.page) page = app.page;
    } catch (e) { /* not loaded yet */ }
    out.page = page;
    return out;
  }

  function featuredTitle() {
    const visible = Array.from(document.querySelectorAll('[id$="-tg-title"]')).find((el) => el.offsetParent !== null);
    return visible ? visible.textContent.trim().slice(0, 160) : "";
  }

  window.dash_clientside = Object.assign({}, window.dash_clientside, {
    cxai: {
      request: function (nClicks, text) {
        const words = (text || "").trim();
        if (!nClicks || !words) return window.dash_clientside.no_update;
        const params = new URLSearchParams(window.location.search);
        const picks = {};
        PICKS.forEach((key) => { const value = stored(key); if (value) picks[key] = value; });
        return {
          text: words.slice(0, 4000),
          path: window.location.pathname,
          tab: (params.get("tab") || "").slice(0, 30),
          picks: picks,
          featured: featuredTitle(),
          viewer: viewerPage(),
          sent: Date.now(), // a new object every time, so the same question can be asked twice
        };
      },
    },
  });
})();
