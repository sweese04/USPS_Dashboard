# The Technical Deep Dive, slide by slide {#part-slides}

<p class="intro">The full presentation, "ChallengeX - Technical Deep Dive.pptx": all 50 slides, each with the speaker notes that go with it. Read it as a narrative, or present from it. It runs about an hour, with a live demo near the end and questions after.</p>

| Part | Slides | Topic | Time |
|---|---|---|---|
| Opening | 1–3 | Title, the project in one breath, the eight parts | ~3 min |
| I | 4–7 | The problem and the data | ~5 min |
| II | 8–11 | What it's built on | ~6 min |
| III | 12–16 | How it was built | ~7 min |
| IV | 17–23 | The PDF pipeline | ~9 min |
| V | 24–33 | What the dashboard explains | ~13 min |
| VI | 34–39 | The AI | ~10 min |
| VII | 40–43 | Governance and security | ~5 min |
| VIII | 44–50 | Wrap-up, the live demo, references and questions | ~5 min + demo |

> **Presenting it.** The deck's numbers are generated from the live data (version 2) by `scripts/build_deep_dive.py`, so they match the dashboard. Run the demo on the safe demo server (`scripts/serve_check.py --live --ai`), which writes everything to a temporary folder, so approvals and the account lock in Act 6 touch nothing real. Two shorter decks exist for tighter slots: "ChallengeX - 15 Minute Presentation.pptx" and "ChallengeX - Dashboard Tour.pptx" (20 slides, about 12 minutes, a page-by-page tour).

### The live demo, in seven stops

| Stop | Account | What to show | Time |
|---|---|---|---|
| 1. Topics and forecasts | Viewer | A Topics graph, its forecast, and the page it was printed on | 4 min |
| 2. Analyst workspace | Analyst | Insights, and a table as printed | 3 min |
| 3. Make a graph and review | Analyst → Reviewer | Propose a graph, then approve it as a second person | 4 min |
| 4. Add data | Analyst | Add data with a deliberate mistake, and watch the checks catch it | 2 min |
| 5. The AI assistant | Analyst | A real question, with checked numbers and Printed in links | 4 min |
| 6. The AI safeguard | Analyst | An attached file with hidden instructions is caught, and the account locks (do last) | 2 min |
| 7. Rollback and the log | Root | A one-step rollback, and the activity log with its integrity check | 1 min |

The full tour takes about 20 minutes; the short version is stops 1, 5 and 6.

@slides
