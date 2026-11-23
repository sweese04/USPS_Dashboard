/* Sub-pages: the tab bar under each page's header (components.subpages).
 *
 * - `cx.selectSubpage` is the clientside callback the shell registers for every page's tabs (layout.py): a tab
 *   (or a step's Back / Next button, or a server callback bumping a tab's n_clicks) shows its panel and hides the
 *   others, marks the tab active (and earlier steps done), keeps ?tab=<key> in the address bar so a refresh, the
 *   back button or a shared link lands on the same tab, and nudges any charts in the newly shown panel to fit it
 *   (Plotly draws charts in hidden panels at the wrong size).
 * - Arrow keys, Home and End move between tabs, as in any tab bar.
 *
 * Nothing here talks to the server, and the tab key only ever selects among the tabs the page drew.
 */
(function () {
  function triggeredId() {
    var ctx = window.dash_clientside && window.dash_clientside.callback_context;
    var hit = ctx && ctx.triggered && ctx.triggered[0];
    if (!hit || !hit.value) return null;  // initial render, or n_clicks reset to 0: nothing chosen
    try { return JSON.parse(hit.prop_id.slice(0, hit.prop_id.lastIndexOf("."))); } catch (e) { return null; }
  }

  function remember(key, first) {
    try {
      var url = new URL(window.location.href);
      if (key === first) url.searchParams.delete("tab"); else url.searchParams.set("tab", key);
      window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
    } catch (e) { /* old browser: the tab still switches, it just isn't kept in the address */ }
  }

  function fitCharts() {
    window.setTimeout(function () {
      window.dispatchEvent(new Event("resize"));
      if (window.Plotly && window.Plotly.Plots) {
        document.querySelectorAll(".cx-panel:not([hidden]) .js-plotly-plot").forEach(function (el) {
          try { window.Plotly.Plots.resize(el); } catch (e) { /* not drawn yet */ }
        });
      }
    }, 60);
  }

  window.dash_clientside = Object.assign({}, window.dash_clientside, {
    cx: Object.assign({}, (window.dash_clientside || {}).cx, {
      selectSubpage: function () {
        var noUpdate = window.dash_clientside.no_update;
        var picked = triggeredId();
        var ctx = window.dash_clientside.callback_context;
        var panels = (ctx.outputs_list && ctx.outputs_list[0]) || [];
        var keys = panels.map(function (o) { return o.id.tab; });
        if (!picked || keys.indexOf(picked.tab) < 0) return [noUpdate, noUpdate, noUpdate];
        var current = keys.indexOf(picked.tab);
        remember(picked.tab, keys[0]);
        fitCharts();
        window.scrollTo({ top: Math.min(window.scrollY, (document.querySelector(".cx-subpages") || document.body).offsetTop - 12), behavior: "smooth" });
        return [
          keys.map(function (_k, i) { return i !== current; }),
          keys.map(function (_k, i) { return "cx-tab" + (i === current ? " is-active" : i < current ? " is-done" : ""); }),
          keys.map(function (_k, i) { return i === current ? "true" : "false"; }),
        ];
      },
    }),
  });

  document.addEventListener("keydown", function (event) {
    var tab = event.target.closest && event.target.closest(".cx-tabs [role=tab]");
    if (!tab) return;
    var tabs = Array.prototype.slice.call(tab.parentNode.querySelectorAll("[role=tab]"));
    var i = tabs.indexOf(tab);
    var next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    var target = tabs[(next + tabs.length) % tabs.length];
    target.focus();
    target.click();
  });
})();
