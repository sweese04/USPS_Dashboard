/* ChallengeX configuration for the PDF.js viewer (written by scripts/fetch_pdfjs.py; don't edit by hand).

   - No browser storage: the viewer would keep a viewing history and preferences in localStorage; it gets an in-memory
     stand-in instead, which is forgotten when the viewer closes.
   - No PDF scripting, no saved preferences, and no default document: it only opens the file the dashboard names.
*/
(function () {
  var memory = {};
  var shim = {
    getItem: function (k) { return Object.prototype.hasOwnProperty.call(memory, k) ? memory[k] : null; },
    setItem: function (k, v) { memory[k] = String(v); },
    removeItem: function (k) { delete memory[k]; },
    clear: function () { memory = {}; },
    key: function (i) { return Object.keys(memory)[i] || null; },
    get length() { return Object.keys(memory).length; },
  };
  try { Object.defineProperty(window, "localStorage", { value: shim, configurable: true }); } catch (e) { /* keep going */ }

  function configure(event) {
    var target = (event && event.detail && event.detail.source) || window;
    var options = target.PDFViewerApplicationOptions;
    if (!options || target !== window) return;
    options.set("enableScripting", false);
    options.set("disablePreferences", true);
    options.set("defaultUrl", "");
    options.set("externalLinkTarget", 2);  // links inside a PDF open in a new tab, never replacing the dashboard
  }
  document.addEventListener("webviewerloaded", configure);
  try { window.parent.document.addEventListener("webviewerloaded", configure); } catch (e) { /* not embedded */ }
})();
