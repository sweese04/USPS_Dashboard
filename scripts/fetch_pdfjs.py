"""Download PDF.js (Mozilla's PDF viewer) once and set it up for the dashboard's in-app viewer.

    .venv/Scripts/python.exe scripts/fetch_pdfjs.py

Fetches the pinned release (VERSION), refuses it unless its SHA-256 matches SHA256, and unpacks it into
dashboard/static/pdfjs/ without what the dashboard doesn't use (source maps, the sample PDF, the debugger, and the
scripting sandbox, since PDF scripting is turned off). It then adds cx-viewer.js to the viewer page, which:

- turns PDF scripting off (a PDF's JavaScript never runs), and ignores saved preferences;
- gives the viewer an in-memory stand-in for browser storage, so it keeps no viewing history or preferences on the
  person's computer (the privacy notice promises local storage holds only one sound setting);
- clears the viewer's default document, so it only ever opens the file the dashboard asks for.

The result is committed; re-run only to upgrade (change VERSION and SHA256 together). PDF.js is Apache-2.0 licensed
(its LICENSE file is kept). Served by dashboard/viewer_route.py at /pdfjs/ (sign-in needed).
"""
from __future__ import annotations

import hashlib
import io
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

VERSION = "4.10.38"
SHA256 = "32bdd9c5198b77dbaa8f02de81f34476888b3abdd64b9fb5f607f81f01487e6a"
URL = f"https://github.com/mozilla/pdf.js/releases/download/v{VERSION}/pdfjs-{VERSION}-dist.zip"
OUT = Path(__file__).resolve().parent.parent / "dashboard" / "static" / "pdfjs"
DROP = ("web/compressed.tracemonkey-pldi-09.pdf", "web/debugger.mjs", "web/debugger.css", "build/pdf.sandbox.mjs")

CONFIG_JS = """/* ChallengeX configuration for the PDF.js viewer (written by scripts/fetch_pdfjs.py; don't edit by hand).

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
"""


def main() -> int:
    """Download, verify, unpack and configure PDF.js."""
    print(f"Downloading PDF.js {VERSION} ...")
    with urllib.request.urlopen(URL, timeout=60) as resp:  # noqa: S310 (fixed https URL, checked by SHA-256 below)
        data = resp.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        print(f"Refusing the download: SHA-256 {digest} doesn't match the pinned {SHA256}.", file=sys.stderr)
        return 1
    if OUT.exists():
        shutil.rmtree(OUT)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for member in archive.infolist():
            name = member.filename
            if member.is_dir() or name.endswith(".map") or name in DROP:
                continue
            target = (OUT / name).resolve()
            if OUT.resolve() not in target.parents:  # never write outside the folder, whatever the archive says
                raise ValueError(f"Unexpected path in the archive: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(member))
    (OUT / "web" / "cx-viewer.js").write_text(CONFIG_JS, encoding="utf-8")
    viewer = OUT / "web" / "viewer.html"
    html = viewer.read_text(encoding="utf-8")
    hook = '<script src="../build/pdf.mjs" type="module"></script>'
    if hook not in html:
        raise ValueError("viewer.html changed shape; update scripts/fetch_pdfjs.py")
    viewer.write_text(html.replace(hook, '<script src="cx-viewer.js"></script>\n' + hook, 1), encoding="utf-8")
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"PDF.js {VERSION} is in {OUT} ({size / 2**20:.1f} MB).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
