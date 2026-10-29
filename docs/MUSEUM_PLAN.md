# Museum view: plan (on hold)

**Status:** on hold as of 2026-10-28. Pick this up once the main dashboard is more polished. Nothing below has been built.

## The idea

A second, separate experience alongside the dashboard: a cinematic 3D walk through a USPS-style museum, somewhere between a video game and Google Street View. It is **look, don't touch**. Visitors watch the graphs on display as exhibits and don't interact with anything.

The current dashboard stays exactly as it is. The museum is its own page; it doesn't replace or restyle anything.

## Background

`Yes. It's a realistic build, and yo.txt` (repo root) holds notes from another Claude session. They assumed the **whole site** would become a museum walk, with real clickable Plotly charts in each exhibit, and recommended a "CSS 3D camera" over the existing Dash pages. That recommendation no longer fits: its main advantage was keeping the charts clickable, and the museum is now view-only and separate.

These rules from those notes still apply:

- **Readable on arrival:** the camera stops square-on to each exhibit.
- **Short trips:** moves between stops are short.
- **Reduced motion:** visitors who set it get a simpler version.
- **Real links:** each exhibit has its own link.
- **Performance:** only the area near the camera does live work.

The art direction comes from the reference images in the repo root (`Gemini_Generated_Image_*.jpg`) and the existing post-office lobby theme: white marble, cast bronze, brass, postal navy and glass display cases.

## The main decision: video or real-time 3D

| | A. Real-time 3D tour that plays like a video **(recommended)** | B. A rendered video file | C. Video background with live charts placed on top |
|---|---|---|---|
| What the viewer sees | Opens, plays by itself on a fixed camera path, loops. Looks like a video. | An MP4 | A video of the building; live charts fade in when the camera stops |
| Charts stay current | **Yes.** Drawn from the published data on each visit | **No.** Every approved request makes it out of date until someone renders it again | Yes |
| Numbers readable | Sharp: drawn at full resolution, camera square-on | Video compression blurs small numbers | Sharp when stopped, missing while moving |
| How it's built | Three.js (a 3D library) inside this repo; can be built and tested here | Recorded from A, or made in Blender | Needs 3D art made in Blender, outside this repo |
| Risk | Needs WebGL (graphics support) in the browser; old laptops may stutter | Plays anywhere; files are tens of MB | Lining up the charts with the video is fiddly |

**Recommendation: A, with B as a fallback and a sharing option.** The data changes through reviewed versions (see Data versions), so a plain video would go stale with every approval. A real-time tour is always current and still feels like a video. If a browser can't run WebGL, the page plays a recorded MP4 of the same tour instead. That same recording gives a file for presentations or a lobby TV.

## How the tour plays

There are 6 Topics groups (Mail volume, Correspondence, Bills & payments, Advertising, Periodicals, Packages) and 15 curated graphs. At about 8 seconds per exhibit plus 3–4 seconds per move, one loop runs about 3 minutes.

1. **Entrance.** Bronze doors open, echoing the welcome page's entrance (`dashboard/assets/welcome.js`).
2. **Rotunda.**
   - The headline numbers (reports, tables, values, years) appear as glass display cases, as in the first reference image.
   - The glass US map table from the welcome page sits in the centre, reusing its map art (`dashboard/assets/welcome/`: `relief.png`, `borders.svg`, `slab.svg`, `rim.svg`).
3. **Six galleries, one per topic.**
   - Each graph hangs on a marble wall in a bronze frame with a brass caption plaque (title, the question it answers, latest year).
   - Each room also has one sculpture-style 3D column chart, in the style of `dashboard/crystal_chart.py`.
4. **Archive hall.** A glass case holding the report editions as documents.
5. **Exit,** then the tour loops back to the entrance.

The charts are drawn in the museum's own style onto high-resolution images inside the scene, not as clickable Plotly charts, since nothing needs touching. When the camera stops, a small caption overlay appears so the text is perfectly sharp.

Cinematic touches: soft light, a slight glow on brass, a gentle vignette and film grain, and eased camera moves.

## Keeping the two sites apart

This is the key technical point. Dash automatically loads **every** file in `dashboard/assets/` on **every** page. If the Three.js library went there, the existing dashboard would get slower. So:

- The museum is its own route (e.g. `/museum`) with its own HTML page and its own static folder (e.g. `dashboard/museum/static/`), served by Flask outside Dash, the way `/login` is.
- Existing pages, styles and scripts aren't edited.
- The only touches to shared code:
  - register the route;
  - add one data endpoint (e.g. `/museum/data.json`), built from the Topics graphs via `dashboard/indicator_view.py` `compute()`;
  - optionally, one sidebar link.
- It goes through the security work in `docs/SECURITY.md`:
  - **Sign-in:** the same sign-in is required (`dashboard/auth.py`).
  - **Data endpoint:** it checks the account's permission.
  - **Activity log:** each visit is recorded (`auth/audit.py`). The `guard_layout` hook won't do this for a non-Dash page, so the route must call `audit()` itself.
  - **Security policy:** Three.js is bundled locally at a pinned version, because the Content-Security-Policy (`dashboard/security.py`) only allows scripts from this server. Three.js needs nothing the policy blocks.

## Things to watch

- **Idle timeout vs. a lobby screen.** Sessions end after `SESSION_IDLE_MINUTES` (default 60) without a click, and the tour itself involves no clicks. In a browser tab that's fine, because the data loads up front. On a looping TV it would sign out and stop refreshing. That needs either a "display" account with its own rule or a museum-only exception.
- **Branding.** The second reference image shows a USPS-style eagle seal and "USPS MUSEUM". The app deliberately uses an original post-horn emblem (`dashboard/assets/brand/emblem.svg`). Keep that unless an official logo file is supplied; the app already picks one up from `dashboard/assets/brand/usps-logo.*`.
- **Performance target:** smooth playback at 1080p on a normal laptop's built-in graphics. Rooms the camera isn't near don't render. If the frame rate drops, quality steps down automatically.
- **Accessibility:**
  - With reduced motion on, the tour becomes a slideshow of the exhibits with crossfades.
  - A hidden text list gives every exhibit's title and figures for screen readers.
  - Esc returns to the dashboard.
- **Testing:**
  - Unit tests for the data endpoint (permissions and shape).
  - Extend `scripts/csp_check.py` to cover `/museum`.
  - Take screenshots at each stop with headless Chrome (WebGL in headless Chrome may need the SwiftShader flags).

## Phases (each ends with screenshots for approval)

0. **Decisions:** answers to the open questions below.
1. **Skeleton.**
   - The `/museum` route, kept separate from Dash, with sign-in, permission and visit logging.
   - The data endpoint, and tests for it.
2. **Rough layout.**
   - Plain shapes for the rotunda and one gallery, with the camera moving on its path.
   - Approve the layout and pacing before any polish.
3. **Exhibits.** Live charts in frames, plaques, display cases, the map table and the archive case.
4. **Cinematic polish.** Marble and bronze materials (reusing `dashboard/assets/textures/`), lighting, effects and the door opening.
5. **Hardening.** WebGL and video fallbacks, the reduced-motion version, performance tuning, and the browser check.
6. **Optional:** recording the tour to MP4.

## Open questions

1. **Approach:** A (recommended), B or C?
2. **Exhibits:** all 15 Topics graphs, or a curated subset? Also the headline numbers and the reports case?
3. **Access:** should every account (including viewers) see it? How do people get there: a new sidebar link (a small change to the current site), a button on the welcome page, or just the `/museum` URL?
4. **Controls:**
   - pure autoplay;
   - autoplay plus pause, skip and exit;
   - or Street View-style dragging to look around while staying on the path?
5. **Lobby TV:** will this loop on a display unattended? That decides the idle-timeout handling.
6. **Sound:** quiet ambient sound (muted by default), or none?
7. **Seal:** the original emblem, or will an official USPS logo be provided?
