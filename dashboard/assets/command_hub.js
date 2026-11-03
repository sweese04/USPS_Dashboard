/* Command hub overlay: the picker behind every `command_hub()` trigger (dashboard/command_hub.py).
 *
 * One overlay element is built on <body>, outside Dash's React tree, and shared by
 * every hub on the page. Dash talks to it through two doors:
 *   - in: the clientside callback `commandHub.sync` hands over each hub's catalog and
 *     committed value, and gets the trigger's label back;
 *   - out: confirming a card (or browsing a lazy hub's category) writes the hub's
 *     stores with dash_clientside.set_props, which fires the page callbacks.
 *
 * Keys: Ctrl/Cmd+K opens or closes the hub; arrows move between the search box,
 * the category list and the card grid; Enter confirms (on multi-select hubs it toggles
 * the card, and Ctrl/Cmd+Enter confirms); Esc closes.
 */
(function () {
  "use strict";

  var ALL = "\u0000all";       // the "All" category non-lazy hubs get in front
  var SOUND_KEY = "cx-hub-sound";
  var CLOSE_MS = 140;
  var isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

  var hubs = {};      // hub id -> {catalog, value, label: [title, meta]}
  var lastHub = null; // Ctrl+K reopens the hub used last, when it's on the page
  var ui = null;      // overlay elements, built on first open
  var view = null;    // open overlay: {hub, category, query, pending, focus, results, returnFocus}

  // -- small helpers ---------------------------------------------------------

  function h(tag, attrs, children) {
    var el = document.createElement(tag);
    for (var k in attrs || {}) {
      if (attrs[k] == null || attrs[k] === false) continue;
      if (k === "class") el.className = attrs[k];
      else if (k === "text") el.textContent = attrs[k];
      else if (k.slice(0, 2) === "on") el.addEventListener(k.slice(2), attrs[k]);
      else el.setAttribute(k, attrs[k] === true ? "" : attrs[k]);
    }
    (children || []).forEach(function (c) { if (c != null) el.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return el;
  }

  function storage(key, value) {
    try {
      if (value === undefined) return window.localStorage.getItem(key);
      window.localStorage.setItem(key, value);
    } catch (e) { /* private mode or blocked storage: the setting just isn't remembered */ }
    return null;
  }

  function trigger(hubId) { return document.getElementById(hubId + "-trigger"); }

  function setProps(id, props) {
    var dc = window.dash_clientside;
    if (dc && dc.set_props) dc.set_props(id, props);
  }

  function categoryLabel(catalog, id) {
    var cats = (catalog && catalog.categories) || [];
    for (var i = 0; i < cats.length; i++) if (cats[i].id === id) return cats[i].label;
    return id || "";
  }

  function findItem(catalog, value) {
    var items = (catalog && catalog.items) || [];
    for (var i = 0; i < items.length; i++) if (items[i].value === value) return items[i];
    return null;
  }

  function labelFor(catalog, item) {
    var meta = [item.category && categoryLabel(catalog, item.category), item.number && "Table " + item.number, item.page != null && "p. " + item.page];
    return [item.title, meta.filter(Boolean).join(" · ") || item.description || ""];
  }

  /* Trigger label for a multi-select hub: the picked titles, and how many from which group. */
  function multiLabel(catalog, values) {
    var picked = (values || []).map(function (v) { return findItem(catalog, v); }).filter(Boolean);
    if (!picked.length) return ["Nothing selected yet", "Click to choose"];
    var groups = picked.map(function (it) { return it.category; }).filter(function (g, i, all) { return all.indexOf(g) === i; });
    var named = groups.length === 1 && groups[0] && groups[0] !== catalog.other;
    var meta = picked.length + " selected" + (named ? " · " + categoryLabel(catalog, groups[0]) : "");
    return [picked.map(function (it) { return it.title; }).join(", "), meta];
  }

  function sameValue(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

  // -- sound (off by default; tiny synthesized blips, no files) ----------------

  var audio = null;
  function soundOn() { return storage(SOUND_KEY) === "on"; }
  function blip(kind) {
    if (!soundOn()) return;
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      var tones = { move: [[880, 0.025]], open: [[440, 0.05], [880, 0.07]], confirm: [[660, 0.05], [1320, 0.09]], close: [[520, 0.05]] }[kind];
      var t = audio.currentTime;
      tones.forEach(function (tone) {
        var osc = audio.createOscillator(), gain = audio.createGain();
        osc.type = "triangle";
        osc.frequency.value = tone[0];
        gain.gain.setValueAtTime(0.0001, t);
        gain.gain.exponentialRampToValueAtTime(0.05, t + 0.008);
        gain.gain.exponentialRampToValueAtTime(0.0001, t + tone[1]);
        osc.connect(gain).connect(audio.destination);
        osc.start(t);
        osc.stop(t + tone[1] + 0.02);
        t += tone[1] * 0.7;
      });
    } catch (e) { /* no Web Audio: stay silent */ }
  }

  // -- overlay ---------------------------------------------------------------

  function build() {
    ui = {};
    ui.search = h("input", {
      class: "hub-search-input", type: "search", autocomplete: "off", spellcheck: "false",
      "aria-label": "Search", "aria-controls": "hub-grid",
      oninput: function () {
        // Starting a search on a hub that holds every item searches all of it; a category click narrows it again.
        if (!view.query && ui.search.value && !hubs[view.hub].catalog.lazy) view.category = ALL;
        view.query = ui.search.value; view.focus = 0; render();
      },
      onkeydown: onSearchKey,
    });
    ui.count = h("span", { class: "hub-count", "aria-live": "polite" });
    ui.nav = h("div", { class: "hub-nav-list", role: "tablist", "aria-orientation": "vertical", onkeydown: onNavKey });
    ui.navTitle = h("div", { class: "hub-pane-label" });
    ui.grid = h("div", { class: "hub-grid", id: "hub-grid", role: "listbox", onkeydown: onGridKey });
    ui.title = h("h2", { class: "hub-title", id: "hub-title" });
    ui.sound = h("button", { class: "hub-icon-btn hub-sound", type: "button", onclick: toggleSound });
    ui.confirm = h("button", { class: "btn btn-primary hub-confirm", type: "button", onclick: confirm }, ["Confirm selection"]);
    ui.selectShown = h("button", { class: "btn btn-ghost hub-multi-only", type: "button", onclick: function () { pickShown(true); } }, ["Select shown"]);
    ui.clear = h("button", { class: "btn btn-ghost hub-multi-only", type: "button", onclick: function () { pickShown(false); } }, ["Clear"]);
    ui.picked = h("span", { class: "hub-picked hub-multi-only", "aria-live": "polite" });
    ui.enterHint = h("span", {});
    ui.modKey = h("kbd", { text: isMac ? "⌘" : "Ctrl" });

    ui.panel = h("div", { class: "hub-panel", role: "dialog", "aria-modal": "true", "aria-labelledby": "hub-title", onkeydown: onPanelKey }, [
      h("header", { class: "hub-head" }, [
        h("span", { class: "hub-head-mark", "aria-hidden": "true", text: "◈" }),
        ui.title,
        h("span", { class: "hub-head-keys", "aria-hidden": "true" }, [ui.modKey, h("kbd", { text: "K" })]),
        h("span", { class: "hub-head-spacer" }),
        ui.sound,
        h("button", { class: "hub-icon-btn", type: "button", "aria-label": "Close", onclick: function () { close(); } }, ["✕"]),
      ]),
      h("div", { class: "hub-body" }, [
        h("nav", { class: "hub-nav" }, [ui.navTitle, ui.nav]),
        h("section", { class: "hub-main" }, [
          h("div", { class: "hub-search" }, [h("span", { class: "hub-search-icon", "aria-hidden": "true", text: "⌕" }), ui.search, ui.count]),
          ui.grid,
        ]),
      ]),
      h("footer", { class: "hub-foot" }, [
        h("div", { class: "hub-hints", "aria-hidden": "true" }, [
          h("span", {}, [h("kbd", { text: "↑" }), h("kbd", { text: "↓" }), h("kbd", { text: "←" }), h("kbd", { text: "→" }), " Move"]),
          ui.enterHint,
          h("span", { class: "hub-multi-only" }, [h("kbd", { text: isMac ? "⌘" : "Ctrl" }), h("kbd", { text: "Enter" }), " Confirm"]),
          h("span", {}, [h("kbd", { text: "Esc" }), " Close"]),
        ]),
        h("div", { class: "hub-actions" }, [
          ui.picked,
          ui.selectShown,
          ui.clear,
          h("button", { class: "btn btn-ghost", type: "button", onclick: function () { close(); } }, ["Cancel"]),
          ui.confirm,
        ]),
      ]),
    ]);
    ui.root = h("div", { class: "hub-overlay", hidden: true, onmousedown: function (e) { if (e.target === ui.root) close(); } }, [ui.panel]);
    document.body.appendChild(ui.root);
  }

  function open(hubId) {
    var state = hubs[hubId], btn = trigger(hubId);
    if (!state || !state.catalog || !btn) return;
    if (!ui) build();
    var catalog = state.catalog, multi = !!catalog.multi;
    var current = findItem(catalog, multi ? (state.value || [])[0] : state.value);
    var noNav = !catalog.lazy && (catalog.categories || []).length < 2; // a short flat list needs no category rail
    lastHub = hubId;
    view = {
      hub: hubId,
      multi: multi,
      category: catalog.lazy ? catalog.category : (current && !noNav ? current.category : ALL),
      query: "",
      pending: multi ? (state.value || []).slice() : state.value,
      focus: 0,
      results: [],
      returnFocus: document.activeElement && document.activeElement !== document.body ? document.activeElement : btn,
    };
    ui.title.textContent = btn.getAttribute("data-hub-title") || "Select";
    ui.search.placeholder = btn.getAttribute("data-hub-placeholder") || "Search";
    ui.navTitle.textContent = btn.getAttribute("data-hub-nav") || "Categories";
    ui.search.value = "";
    ui.panel.classList.toggle("is-multi", multi);
    ui.panel.classList.toggle("hub-no-nav", noNav);
    ui.enterHint.textContent = "";
    [h("kbd", { text: "Enter" }), multi ? " Toggle" : " Select"].forEach(function (n) { ui.enterHint.appendChild(typeof n === "string" ? document.createTextNode(n) : n); });
    updateSound();
    clearTimeout(ui.closing);
    ui.root.classList.remove("is-closing");
    ui.root.hidden = false;
    document.body.classList.add("hub-open");
    var app = document.getElementById("react-entry-point");
    if (app) app.inert = true; // nothing behind the overlay can take focus or clicks
    render();
    var at = view.results.indexOf(current);
    if (at >= 0) { view.focus = at; render(); scrollToFocus(); }
    ui.search.focus();
    blip("open");
  }

  function close(confirmed) {
    if (!view) return;
    var back = view.returnFocus;
    view = null;
    var app = document.getElementById("react-entry-point");
    if (app) app.inert = false;
    document.body.classList.remove("hub-open");
    ui.root.classList.add("is-closing");
    ui.closing = setTimeout(function () { ui.root.hidden = true; ui.root.classList.remove("is-closing"); }, CLOSE_MS);
    if (back && back.focus) back.focus();
    if (!confirmed) blip("close");
  }

  function confirm() {
    if (!view || view.pending == null) return;
    var state = hubs[view.hub], value = view.multi ? view.pending.slice() : view.pending;
    if (view.multi) state.label = multiLabel(state.catalog, value);
    else {
      var item = findItem(state.catalog, value);
      if (item) state.label = labelFor(state.catalog, item);
    }
    var hubId = view.hub, changed = !sameValue(value, state.value);
    blip("confirm");
    close(true);
    if (changed) {
      state.value = value;
      setProps(hubId, { data: value });
    }
  }

  function chooseCategory(id) {
    if (!view || id === view.category) return;
    var state = hubs[view.hub];
    view.category = id;
    view.focus = 0;
    if (state.catalog.lazy && state.catalog.category !== id) setProps(view.hub + "-browse", { data: id });
    blip("move");
    render();
  }

  function isPicked(value) { return view.multi ? view.pending.indexOf(value) >= 0 : view.pending === value; }

  /* Click, Space or Enter on a card: pick it (single) or toggle it (multi-select). */
  function pick(value) {
    if (!view.multi) view.pending = value;
    else if (isPicked(value)) view.pending = view.pending.filter(function (v) { return v !== value; });
    else view.pending = view.pending.concat([value]);
    blip("move");
  }

  /* Multi-select: add every card currently shown, or remove them (everything, when nothing is filtered). */
  function pickShown(on) {
    var shown = view.results.map(function (it) { return it.value; });
    if (on) view.pending = view.pending.concat(shown.filter(function (v) { return view.pending.indexOf(v) < 0; }));
    else view.pending = view.query || view.category !== ALL ? view.pending.filter(function (v) { return shown.indexOf(v) < 0; }) : [];
    blip("move");
    render();
  }

  // -- rendering -------------------------------------------------------------

  function tokens(query) { return query.toLowerCase().split(/\s+/).filter(Boolean); }

  function matches(item, words) {
    if (!words.length) return true;
    var text = item._text || (item._text = [item.title, item.number, item.description, (item.badges || []).map(badgeText).join(" ")].join(" ").toLowerCase());
    return words.every(function (w) { return text.indexOf(w) >= 0; });
  }

  function rank(item, query) {
    var q = query.trim().toLowerCase(), num = (item.number || "").toLowerCase();
    if (!q) return 0;
    if (num === q) return 0;
    if (num.indexOf(q) === 0) return 1;
    if (item.title.toLowerCase().indexOf(q) === 0) return 2;
    return 3;
  }

  function badgeText(b) { return typeof b === "string" ? b : b.text; }

  function highlight(text, words) {
    if (!words.length) return [text];
    var lower = text.toLowerCase(), marks = [];
    words.forEach(function (w) {
      for (var i = lower.indexOf(w); i >= 0; i = lower.indexOf(w, i + w.length)) marks.push([i, i + w.length]);
    });
    marks.sort(function (a, b) { return a[0] - b[0]; });
    var out = [], at = 0;
    marks.forEach(function (m) {
      if (m[0] < at) return; // overlapping match
      if (m[0] > at) out.push(text.slice(at, m[0]));
      out.push(h("mark", { text: text.slice(m[0], m[1]) }));
      at = m[1];
    });
    if (at < text.length) out.push(text.slice(at));
    return out;
  }

  function render() {
    // Rebuilding drops the focused category or card; put focus back in the same zone afterwards.
    var zone = ui.nav.contains(document.activeElement) ? "nav" : ui.grid.contains(document.activeElement) ? "grid" : null;
    draw();
    if (zone === "nav") focusNav();
    else if (zone === "grid") { if (view.results.length) focusCard(); else ui.search.focus(); }
  }

  function draw() {
    var state = hubs[view.hub], catalog = state.catalog, words = tokens(view.query);
    var loading = catalog.lazy && catalog.category !== view.category;
    var items = catalog.items || [];

    // Left: categories, with how many cards match the search in each (when known).
    var counts = {};
    items.forEach(function (it) { if (matches(it, words)) counts[it.category] = (counts[it.category] || 0) + 1; });
    var cats = (catalog.categories || []).slice();
    if (!catalog.lazy) cats.unshift({ id: ALL, label: "All", count: items.length });
    ui.nav.textContent = "";
    cats.forEach(function (c) {
      var active = c.id === view.category;
      var known = !catalog.lazy || c.id === catalog.category;
      var n = !words.length || !known ? c.count : (c.id === ALL ? Object.keys(counts).reduce(function (s, k) { return s + counts[k]; }, 0) : counts[c.id] || 0);
      ui.nav.appendChild(h("button", {
        class: "hub-cat" + (active ? " is-active" : "") + (words.length && known && !n ? " is-empty" : ""),
        type: "button", role: "tab", "aria-selected": active ? "true" : "false", tabindex: active ? "0" : "-1",
        "data-cat": c.id,
        onclick: function () { chooseCategory(c.id); },
      }, [h("span", { class: "hub-cat-label", text: c.label }), n != null ? h("span", { class: "hub-cat-count", text: String(n) }) : null]));
    });

    // Right: cards in the active category that match the search, best matches first.
    ui.grid.textContent = "";
    ui.grid.classList.toggle("is-loading", loading);
    ui.grid.setAttribute("aria-multiselectable", view.multi ? "true" : "false");
    if (loading) {
      view.results = [];
      for (var s = 0; s < 6; s++) ui.grid.appendChild(h("div", { class: "hub-card hub-skeleton", "aria-hidden": "true" }));
      ui.count.textContent = "Loading…";
      ui.confirm.disabled = view.pending == null;
      return;
    }
    var results = items
      .map(function (it, i) { return { it: it, i: i }; })
      .filter(function (x) { return (view.category === ALL || x.it.category === view.category) && matches(x.it, words); })
      .sort(function (a, b) { return rank(a.it, view.query) - rank(b.it, view.query) || a.i - b.i; })
      .map(function (x) { return x.it; });
    view.results = results;
    view.focus = Math.max(0, Math.min(view.focus, results.length - 1));
    ui.count.textContent = results.length + (results.length === 1 ? " result" : " results");
    if (!results.length) {
      ui.grid.appendChild(h("div", { class: "hub-empty" }, [
        h("strong", { text: "No matches" }),
        h("span", { text: words.length ? "Try fewer or different words, or pick another category on the left." : "There is nothing in this category yet." }),
      ]));
    }
    results.forEach(function (it, i) {
      var selected = isPicked(it.value);
      var current = view.multi ? (state.value || []).indexOf(it.value) >= 0 : it.value === state.value;
      var head = [it.number ? h("span", { class: "hub-card-number", text: it.number }) : null];
      if (view.category === ALL) head.push(h("span", { class: "hub-card-cat", text: categoryLabel(catalog, it.category) }));
      head.push(h("span", { class: "hub-card-spacer" }));
      if (current) head.push(h("span", { class: "hub-card-current", text: view.multi ? "Shown" : "Current" }));
      if (it.page != null) head.push(h("span", { class: "hub-card-page", text: "p. " + it.page }));
      ui.grid.appendChild(h("div", {
        class: "hub-card" + (selected ? " is-selected" : "") + (i === view.focus ? " is-focused" : ""),
        role: "option", "aria-selected": selected ? "true" : "false", tabindex: i === view.focus ? "0" : "-1",
        id: "hub-card-" + i, style: "--i:" + Math.min(i, 24),
        onclick: function () { view.focus = i; pick(it.value); render(); focusCard(); },
        ondblclick: function () { if (!view.multi) { view.pending = it.value; confirm(); } },
      }, [
        h("div", { class: "hub-card-head" }, head),
        h("div", { class: "hub-card-title" }, highlight(it.title, words)),
        it.description ? h("div", { class: "hub-card-desc" }, highlight(it.description, words)) : null,
        (it.badges || []).length ? h("div", { class: "hub-card-badges" }, it.badges.map(function (b) {
          return h("span", { class: "hub-badge" + (b.tone ? " hub-badge-" + b.tone : ""), text: badgeText(b) });
        })) : null,
      ]));
    });
    ui.search.setAttribute("aria-activedescendant", results.length ? "hub-card-" + view.focus : "");
    ui.confirm.disabled = view.pending == null;
    if (view.multi) ui.picked.textContent = view.pending.length + " selected";
  }

  function cards() { return ui.grid.querySelectorAll(".hub-card:not(.hub-skeleton)"); }
  function scrollToFocus() { var el = cards()[view.focus]; if (el) el.scrollIntoView({ block: "nearest" }); }
  function focusCard() { var el = cards()[view.focus]; if (el) { el.focus({ preventScroll: true }); el.scrollIntoView({ block: "nearest" }); } }
  function columns() {
    var tpl = getComputedStyle(ui.grid).gridTemplateColumns;
    return tpl && tpl !== "none" ? tpl.split(" ").length : 1;
  }
  function focusNav() { var el = ui.nav.querySelector(".is-active") || ui.nav.firstChild; if (el) el.focus(); }

  // -- keyboard --------------------------------------------------------------

  function typeIntoSearch(e) {
    // A printable key pressed in the nav or the grid goes to the search box.
    if (e.key.length !== 1 || e.ctrlKey || e.metaKey || e.altKey) return false;
    ui.search.focus();
    return false; // let the key land in the now-focused input
  }

  function onSearchKey(e) {
    if (e.key === "ArrowDown" && view.results.length) { e.preventDefault(); select(view.focus); focusCard(); }
    else if (e.key === "Enter" && !(e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      var it = view.results[view.focus];
      if (!it) return;
      if (view.multi) { pick(it.value); render(); } else { view.pending = it.value; confirm(); }
    }
  }

  function onNavKey(e) {
    var btns = Array.prototype.slice.call(ui.nav.children), at = btns.indexOf(document.activeElement);
    if (at < 0) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      var next = btns[Math.max(0, Math.min(btns.length - 1, at + (e.key === "ArrowDown" ? 1 : -1)))];
      chooseCategory(next.getAttribute("data-cat"));
      focusNav();
    } else if (e.key === "ArrowRight" || e.key === "Enter") {
      e.preventDefault();
      if (view.results.length) { select(view.focus); focusCard(); }
    } else typeIntoSearch(e);
  }

  function onGridKey(e) {
    if (!e.target.classList.contains("hub-card")) return;
    var n = view.results.length, cols = columns(), i = view.focus;
    var moves = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: cols, ArrowUp: -cols, Home: -i, End: n - 1 - i };
    if (e.key in moves) {
      e.preventDefault();
      if (e.key === "ArrowLeft" && i % cols === 0) { focusNav(); return; } // off the left edge: categories
      if (e.key === "ArrowUp" && i < cols) { ui.search.focus(); return; } // off the top: search
      select(Math.max(0, Math.min(n - 1, i + moves[e.key])));
      focusCard();
    } else if ((e.key === "Enter" && !(e.ctrlKey || e.metaKey)) || e.key === " ") {
      e.preventDefault();
      if (e.key === "Enter" && !view.multi) { view.pending = view.results[i].value; confirm(); }
      else { pick(view.results[i].value); render(); focusCard(); }
    } else typeIntoSearch(e);
  }

  /* Arrow keys: move the focus; on single-choice hubs the selection follows it. */
  function select(i) {
    if (i !== view.focus) blip("move");
    view.focus = i;
    if (view.results[i] && !view.multi) view.pending = view.results[i].value;
    render();
  }

  function onPanelKey(e) {
    if (e.key === "Tab") trapFocus(e);
  }

  function trapFocus(e) {
    var focusables = Array.prototype.filter.call(
      ui.panel.querySelectorAll('button:not([disabled]), input, [tabindex="0"]'),
      function (el) { return el.offsetParent !== null; }
    );
    if (!focusables.length) return;
    var first = focusables[0], last = focusables[focusables.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }

  function toggleSound() {
    storage(SOUND_KEY, soundOn() ? "off" : "on");
    updateSound();
    blip("confirm");
  }

  function updateSound() {
    var on = soundOn();
    ui.sound.textContent = "SFX";
    ui.sound.classList.toggle("is-on", on);
    ui.sound.setAttribute("aria-pressed", on ? "true" : "false");
    ui.sound.setAttribute("aria-label", "Sound effects " + (on ? "on" : "off"));
    ui.sound.title = "Sound effects " + (on ? "on" : "off");
  }

  // -- global wiring -----------------------------------------------------------

  document.addEventListener("click", function (e) {
    var btn = e.target.closest && e.target.closest("[data-hub]");
    if (btn) open(btn.getAttribute("data-hub"));
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && view) { e.preventDefault(); close(); return; }
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && view) { e.preventDefault(); confirm(); return; }
    if (!((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k")) return;
    e.preventDefault();
    if (view) { close(); return; }
    var target = lastHub && trigger(lastHub) ? lastHub : null;
    if (!target) {
      var btn = document.querySelector('[data-hub][data-hub-shortcut="true"]') || document.querySelector("[data-hub]");
      target = btn && btn.getAttribute("data-hub");
    }
    if (target) open(target);
  });

  // Page navigation unmounts the triggers; don't leave an overlay open over a page that no longer has its hub.
  window.addEventListener("popstate", function () { if (view) close(); });

  window.dash_clientside = window.dash_clientside || {};
  window.dash_clientside.commandHub = {
    /* Clientside callback: store the hub's catalog and value, return the trigger's [title, meta]. */
    sync: function (catalog, value, hubId) {
      var state = hubs[hubId] || (hubs[hubId] = {});
      state.catalog = catalog;
      state.value = value;
      if (catalog && catalog.multi) state.label = multiLabel(catalog, value);
      else {
        var item = findItem(catalog, value);
        if (item) state.label = labelFor(catalog, item);
        else if (value == null) state.label = null;
      }
      if (view && view.hub === hubId) render(); // a lazy category arrived while open
      if (isMac) document.querySelectorAll(".hub-key-mod").forEach(function (k) { k.textContent = "⌘"; });
      if (!catalog) return ["Loading…", ""];
      if (!state.label) return [(catalog.items || []).length ? "Choose…" : "Nothing to choose from yet", ""];
      return state.label;
    },
  };
})();
