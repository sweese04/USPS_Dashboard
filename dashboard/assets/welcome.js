/* Welcome page entrance (dashboard/pages/welcome.py, styles in welcome.css).
 *
 * While the Welcome page is mounted: the body stops scrolling, the sidebar and top bar
 * behind it are made inert, the light layer in fx.js pauses, and the pointer tilts the map
 * a little. Clicking, scrolling down, swiping up or pressing Enter / Space / ↓ plays the
 * entrance: the camera dives into the map, two frosted glass doors close over it, the
 * hidden Overview link is clicked, and the doors open on the dashboard once it has drawn.
 * The doors live on <body>, outside Dash's React tree, so they survive the page change.
 */
(function () {
  "use strict";

  var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var DOORS_CLOSE_AT = reducedMotion ? 0 : 520;   // ms into the dive
  var NAVIGATE_AT = reducedMotion ? 160 : 1080;   // doors shut and the dive is over
  var MAX_WAIT = 2500;                            // open the doors even if the Overview is slow
  var entering = false;
  var touchY = null;

  function welcome() { return document.getElementById("welcome"); }

  // -- page state ----------------------------------------------------------------------

  function sync() {
    var open = !!welcome();
    document.body.classList.toggle("welcome-open", open);
    ["sidebar", "topbar"].forEach(function (cls) {
      var el = document.querySelector("." + cls);
      if (el) el.inert = open;
    });
    if (!open) entering = false;
  }
  new MutationObserver(sync).observe(document.documentElement, { childList: true, subtree: true });

  // -- entrance ------------------------------------------------------------------------

  function curtain() {
    var el = document.createElement("div");
    el.className = "wm-curtain";
    el.setAttribute("aria-hidden", "true");
    el.innerHTML =
      '<div class="wm-door wm-door-top"></div><div class="wm-door wm-door-bottom"></div>' +
      '<div class="wm-curtain-seam"></div>' +
      '<div class="wm-curtain-hud"><div class="wm-curtain-label">Opening dashboard</div><div class="wm-curtain-bar"></div></div>';
    document.body.appendChild(el);
    return el;
  }

  function enter() {
    var page = welcome();
    if (!page || entering) return;
    entering = true;
    page.classList.add("is-entering");
    var doors = curtain();

    setTimeout(function () {
      void doors.offsetWidth; // start the door transition from its open position
      doors.classList.add("is-closed");
    }, DOORS_CLOSE_AT);

    setTimeout(function () {
      var link = document.getElementById("welcome-go");
      if (link) link.click();
      var started = Date.now();
      (function waitForDashboard() {
        var ready = !welcome() && document.querySelector("#_pages_content .page-header");
        if (ready || Date.now() - started > MAX_WAIT) {
          setTimeout(function () {
            doors.classList.add("is-opening");
            doors.classList.remove("is-closed");
            setTimeout(function () { doors.remove(); }, 650);
          }, ready ? 180 : 0);
          return;
        }
        requestAnimationFrame(waitForDashboard);
      })();
    }, NAVIGATE_AT);
  }

  // -- input -----------------------------------------------------------------------------

  document.addEventListener("click", function (e) {
    if (welcome() && welcome().contains(e.target)) enter();
  });

  document.addEventListener("wheel", function (e) {
    if (welcome() && e.deltaY > 8) enter();
  }, { passive: true });

  document.addEventListener("keydown", function (e) {
    if (!welcome() || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "Enter" || e.key === " " || e.key === "ArrowDown" || e.key === "PageDown") {
      e.preventDefault();
      enter();
    }
  });

  document.addEventListener("touchstart", function (e) {
    touchY = welcome() ? e.touches[0].clientY : null;
  }, { passive: true });
  document.addEventListener("touchmove", function (e) {
    if (touchY != null && touchY - e.touches[0].clientY > 40) { touchY = null; enter(); }
  }, { passive: true });

  // Pointer parallax: the map leans a few degrees toward the cursor.
  var pending = false, px = 0, py = 0;
  document.addEventListener("pointermove", function (e) {
    if (reducedMotion || !welcome() || entering) return;
    px = e.clientX / window.innerWidth - 0.5;
    py = e.clientY / window.innerHeight - 0.5;
    if (pending) return;
    pending = true;
    requestAnimationFrame(function () {
      pending = false;
      var page = welcome();
      if (!page) return;
      page.style.setProperty("--px", px.toFixed(3));
      page.style.setProperty("--py", py.toFixed(3));
    });
  }, { passive: true });
})();
