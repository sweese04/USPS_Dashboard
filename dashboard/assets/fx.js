/* Spatial-interface effects. Dash loads every script in assets/ automatically.
 *
 * 1. A canvas behind the app draws drifting caustic light and particle streams
 *    ("live data" flow). Capped at ~30 fps, paused while the tab is hidden or the
 *    page is scrolling, and skipped entirely when the user prefers reduced motion.
 *    Kept cheap because every frame also re-blurs the glass above it: the light
 *    pools are pre-rendered sprites, particle trails are batched into a dozen
 *    strokes, and the canvas is drawn at no more than 1x device pixels.
 * 2. Pointer sheen: every card gets a soft highlight that follows the cursor
 *    (--mx/--my). Nothing tilts or rotates; the panels hold still.
 */
(function () {
  "use strict";

  var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // -- 1. Light layer ---------------------------------------------------------

  function startLightLayer() {
    var canvas = document.createElement("canvas");
    canvas.id = "fx-canvas";
    canvas.setAttribute("aria-hidden", "true");
    document.body.insertBefore(canvas, document.body.firstChild);
    var ctx = canvas.getContext("2d");
    var dpr = Math.min(window.devicePixelRatio || 1, 1); // soft light: extra resolution isn't visible
    var width = 0, height = 0;

    var HUES = [[59, 130, 246], [168, 85, 247], [34, 211, 238]]; // blue, violet, cyan

    function resize() {
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    resize();
    window.addEventListener("resize", resize);

    // Caustics: large soft pools of light that drift and breathe. Each hue's radial
    // gradient is rendered once to a sprite and scaled into place every frame.
    var SPRITE = 256;
    function poolSprite(hue) {
      var c = document.createElement("canvas");
      c.width = c.height = SPRITE;
      var g = c.getContext("2d");
      var half = SPRITE / 2;
      var grad = g.createRadialGradient(half, half, 0, half, half, half);
      grad.addColorStop(0, "rgba(" + hue + ",0.075)");
      grad.addColorStop(0.5, "rgba(" + hue + ",0.03)");
      grad.addColorStop(1, "rgba(" + hue + ",0)");
      g.fillStyle = grad;
      g.fillRect(0, 0, SPRITE, SPRITE);
      return c;
    }
    var sprites = HUES.map(poolSprite);
    var pools = [];
    for (var i = 0; i < 5; i++) {
      pools.push({ sprite: sprites[i % 3], phase: Math.random() * 6.28, speed: 0.00004 + Math.random() * 0.00005, r: 0.28 + Math.random() * 0.22 });
    }

    // Particle streams: points riding a slowly changing flow field, drawn with fading trails.
    var TRAIL = 16;
    var BUCKETS = 4; // trail segments are stroked in this many alpha/width steps per hue
    var particles = [];
    var count = Math.round(Math.min(90, Math.max(40, (window.innerWidth * window.innerHeight) / 22000)));
    function spawn(p) {
      p.x = Math.random() * width;
      p.y = Math.random() * height;
      p.trail = [];
      p.life = 200 + Math.random() * 400;
      p.hue = Math.floor(Math.random() * 3);
      p.speed = 0.6 + Math.random() * 1.1;
      return p;
    }
    for (var j = 0; j < count; j++) particles.push(spawn({}));

    function flow(x, y, t) {
      // Smooth pseudo-noise angle: mostly left-to-right streams that curl gently.
      return Math.sin(y * 0.004 + t * 0.00025) * 0.9 + Math.cos(x * 0.003 - t * 0.0002) * 0.6 - 0.15;
    }

    function drawCaustics(t) {
      ctx.globalCompositeOperation = "lighter";
      for (var i = 0; i < pools.length; i++) {
        var p = pools[i];
        var a = t * p.speed + p.phase;
        var cx = width * (0.5 + 0.42 * Math.sin(a * 1.3 + i));
        var cy = height * (0.5 + 0.38 * Math.cos(a * 0.9 + i * 2));
        var r = Math.max(width, height) * p.r * (0.85 + 0.15 * Math.sin(a * 3));
        ctx.drawImage(p.sprite, cx - r, cy - r, 2 * r, 2 * r);
      }
      // Refraction bands: thin wavering spectral lines, like light through glass.
      for (var k = 0; k < 3; k++) {
        ctx.beginPath();
        var base = height * (0.25 + k * 0.27);
        for (var x = 0; x <= width; x += 24) {
          var y = base + Math.sin(x * 0.006 + t * 0.0004 + k * 2) * 38 + Math.sin(x * 0.017 - t * 0.0007) * 10;
          if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = "rgba(" + HUES[k] + ",0.07)";
        ctx.lineWidth = 26;
        ctx.stroke();
        ctx.strokeStyle = "rgba(" + HUES[(k + 1) % 3] + ",0.10)";
        ctx.lineWidth = 1.2;
        ctx.stroke();
      }
    }

    function drawParticles(t) {
      ctx.globalCompositeOperation = "lighter";
      ctx.lineCap = "round";
      // One path per hue and trail step instead of one stroke per segment.
      var paths = HUES.map(function () {
        var row = [];
        for (var b = 0; b < BUCKETS; b++) row.push(new Path2D());
        return row;
      });
      var heads = new Path2D();
      for (var i = 0; i < particles.length; i++) {
        var p = particles[i];
        var angle = flow(p.x, p.y, t);
        p.x += Math.cos(angle) * p.speed * 1.6;
        p.y += Math.sin(angle) * p.speed;
        p.trail.push(p.x, p.y);
        if (p.trail.length > TRAIL * 2) p.trail.splice(0, 2);
        p.life -= 1;
        if (p.life <= 0 || p.x < -40 || p.x > width + 40 || p.y < -40 || p.y > height + 40) {
          spawn(p);
          if (Math.random() < 0.7) p.x = -20; // most streams enter from the left
          continue;
        }
        var pts = p.trail;
        for (var s = 2; s < pts.length; s += 2) {
          var path = paths[p.hue][Math.min(BUCKETS - 1, Math.floor((s / pts.length) * BUCKETS))];
          path.moveTo(pts[s - 2], pts[s - 1]);
          path.lineTo(pts[s], pts[s + 1]);
        }
        heads.moveTo(p.x + 1.3, p.y);
        heads.arc(p.x, p.y, 1.3, 0, 6.283);
      }
      for (var h = 0; h < HUES.length; h++) {
        for (var b = 0; b < BUCKETS; b++) {
          var level = (b + 0.5) / BUCKETS; // older segments fainter and thinner, as before
          ctx.strokeStyle = "rgba(" + HUES[h] + "," + (level * 0.45).toFixed(3) + ")";
          ctx.lineWidth = 1.6 * level;
          ctx.stroke(paths[h][b]);
        }
      }
      ctx.fillStyle = "rgba(220,240,255,0.85)";
      ctx.fill(heads);
    }

    // Hold the light still while anything scrolls, so scrolling gets the whole frame budget.
    var scrollingUntil = 0;
    window.addEventListener("scroll", function () { scrollingUntil = performance.now() + 150; }, { passive: true, capture: true });

    var last = 0;
    var FRAME_MS = 1000 / 30;
    function frame(t) {
      requestAnimationFrame(frame);
      // Also still while the command hub is open (its full-screen blur would re-run on every frame)
      // and while the Welcome page covers the app.
      var body = document.body.classList;
      if (document.hidden || t < scrollingUntil || t - last < FRAME_MS || body.contains("hub-open") || body.contains("welcome-open")) return;
      last = t;
      ctx.globalCompositeOperation = "source-over";
      ctx.clearRect(0, 0, width, height);
      drawCaustics(t);
      drawParticles(t);
    }
    requestAnimationFrame(frame);
  }

  // -- 2. Pointer sheen ---------------------------------------------------------

  var current = null;
  var pending = null;

  function reset(el) {
    el.style.removeProperty("--mx");
    el.style.removeProperty("--my");
  }

  function apply() {
    var e = pending;
    pending = null;
    var el = e.target.closest ? e.target.closest(".card") : null;
    if (el !== current) {
      if (current) reset(current);
      current = el;
    }
    if (!el) return;
    var rect = el.getBoundingClientRect();
    el.style.setProperty("--mx", (((e.clientX - rect.left) / rect.width) * 100).toFixed(1) + "%");
    el.style.setProperty("--my", (((e.clientY - rect.top) / rect.height) * 100).toFixed(1) + "%");
  }

  document.addEventListener("pointermove", function (e) {
    if (e.pointerType && e.pointerType !== "mouse") return;
    if (!pending) requestAnimationFrame(apply);
    pending = e;
  }, { passive: true });

  document.addEventListener("pointerleave", function () {
    if (current) reset(current);
    current = null;
  });

  if (!reducedMotion) {
    if (document.body) startLightLayer();
    else document.addEventListener("DOMContentLoaded", startLightLayer);
  }
})();
