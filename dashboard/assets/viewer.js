/* The file viewer's buttons (dashboard/pages/viewer.py). Dash loads every asset on every page, so this only listens for
 * clicks on the viewer's own buttons and does nothing anywhere else.
 *
 * - "‹ Back" (.viewer-back) goes back in this tab's history when the person got here from another dashboard page, so they
 *   land where they were (same tab, same scroll); opened directly (a bookmark, a pasted link) it follows its own link.
 * - "⛶ Full screen" (.viewer-full) shows the PDF on the whole screen with the browser's Fullscreen API; where that isn't
 *   available (some phones), it fills the window instead. Esc or "✕ Exit full screen" (.viewer-exit-full) leaves.
 *
 * Nothing is sent to the server or stored.
 */
(function () {
  var startLength = window.history.length;  // entries this tab had when the dashboard loaded

  function cameFromDashboard() {
    if (window.history.length > startLength) return true;  // moved between pages inside the dashboard (dcc.Link)
    try { return !!document.referrer && new URL(document.referrer).origin === window.location.origin; } catch (e) { return false; }
  }

  function fullElement() { return document.fullscreenElement || document.webkitFullscreenElement || null; }

  function leave() {
    var expanded = document.querySelector(".pdf-stage.pdf-expanded");
    if (expanded) { expanded.classList.remove("pdf-expanded"); document.body.classList.remove("pdf-expanded-body"); }
    if (fullElement()) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
  }

  function enter(stage) {
    var request = stage.requestFullscreen || stage.webkitRequestFullscreen;
    var expand = function () { stage.classList.add("pdf-expanded"); document.body.classList.add("pdf-expanded-body"); };
    if (!request) { expand(); return; }
    try {
      var result = request.call(stage);
      if (result && result.catch) result.catch(expand);
    } catch (e) { expand(); }
  }

  document.addEventListener("click", function (event) {
    var target = event.target.closest && event.target.closest(".viewer-back, .viewer-full, .viewer-exit-full");
    if (!target) return;
    if (target.classList.contains("viewer-back")) {
      if (cameFromDashboard()) { event.preventDefault(); window.history.back(); }
      return;  // otherwise the link's own address
    }
    if (target.classList.contains("viewer-exit-full")) { leave(); return; }
    var stage = document.querySelector(".viewer-page .pdf-stage");
    if (stage) enter(stage);
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && document.querySelector(".pdf-stage.pdf-expanded")) leave();
  });
})();
