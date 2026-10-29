# ChallengeX Analytics: scope questions

Two sets of questions:

- **Part 1** checks that what's already built was the right call.
- **Part 2** asks how much more the dashboard should do.

Each question says what exists today (or what adding it would involve), so the answer turns straight into a decision. Answer inline, or mark each one **Keep / Change / Remove** (Part 1) or **Yes / Later / No** (Part 2).

---

## Part 0: The basics (these decide most of the other answers)

1. **Who is this for?** Pick one: a class or challenge project, an internal tool for one team, an official USPS product, or a public website. Security, hosting, accessibility and branding all depend on this.
2. **How many people will use it?** About 5, 50, 500, or the public? And how many at the same time?
3. **Who keeps it running after it's built?** Is there an IT person, or does it have to look after itself?
4. **Where will it run?** One Windows PC (as now, via `start.bat`), a shared server on the office network, or the cloud?
5. **Is there a deadline or budget** that should limit how much more gets built?
6. **Should it ever hold personal or sensitive data,** or only the published Household Diary Study figures? The survey data today is aggregate and public.
7. **Does it need to meet any formal rules?** For example federal accessibility (Section 508 / WCAG 2.1 AA), records retention, or government security baselines (FedRAMP, FISMA).

---

## Part 1: Confirming what's already built

### Data and how it gets in
8. **Survey reports as the source.** The data was extracted from the Household Diary Study PDFs into one table per printed table (585 distinct table titles). Is the HDS the right and only dataset, or are others coming? Examples: other USPS reports, mail volume statistics, census data.
9. **No more PDF extraction.** PDF extraction is retired: new data only arrives through **Add data** as a reviewed request. Is that right, or will new PDF reports keep arriving that someone should be able to load in bulk?
10. **Uploads.** Add data accepts CSV, Excel and pasted tables, matches them to existing tables and flags suspicious values. Are those the file types people actually have? Is anything missing, such as Google Sheets, older `.xls` files, or PDFs?
11. **AI sheet scan.** **Scan with AI** lays out messy spreadsheets, and any value it invents is flagged. Is AI help with data entry acceptable here, or should data entry be human-only?

### Data changes: requests, review, versions
12. **The review process.** Every data change is proposed as a request and approved by a different person (a reviewer), much like code review. Is a second person's approval the right level of control, or is it too slow for a small team?
13. **Version history.** Every approval makes a new, complete copy of the data, every version is kept, and root can roll back. Is keeping every version worth the disk space? Should old versions be removed after a while (`DATA_VERSIONS_KEEP`)?
14. **Who can roll back?** Only root can switch the live data to an older version. Should administrators or reviewers be able to as well?

### Accounts and roles
15. **The five roles:** Viewer, Analyst, Reviewer, Administrator (IT), Root. Do they match the real jobs people will have? Is any role unnecessary, or missing (for example "Report author" or "Guest")?
16. **Administrators don't touch data.** Admins manage accounts but can't propose or approve data changes. Is that separation wanted, or is it in the way for a small team where one person does both?
17. **Viewers' access.** Viewers see only Welcome, Topics and Reports, without AI write-ups. Is that the right amount for a general audience?
18. **Self-service.** Users can only change their own password; an administrator creates every account. Should people be able to request an account or reset a forgotten password by email?

### Exploring the data
19. **Topics.** 15 curated graphs in 6 topic groups are the main view for most people. Is this the right set? Who should choose and maintain it (today, through Graph builder requests)?
20. **Analyst workspace.** Overview, Table Explorer, Compare Across Years, Future Insights and Data Quality show every table exactly as printed. Does anyone need this raw-table view, or is it more than most users will ever open?
21. **Forecasts.** Topics and Future Insights project trends forward, with an appendix explaining the method. Are projections appropriate for official-looking figures? Could they be mistaken for official USPS forecasts? Should they carry a stronger caution or be turned off by default?
22. **Global filters.** The sidebar has report-edition and year-range filters that apply to every page. Are they used, or confusing?

### Reports and AI
23. **PDF reports.** Reports builds a printable PDF (cover, contents, charts, tables, optional AI write-ups and method appendix) using Chrome on the server. Is PDF the format people want? Would Word or PowerPoint be more useful?
24. **AI write-ups.** AI drafts each section's summary, and every number is checked against the data. Unverified numbers are highlighted. Is AI-written text acceptable in a report that might be shared outside the team?
25. **AI assistant.** A chat that searches tables, draws charts, reads attached files and saves draft requests, using the user's own permissions. Is it worth keeping, given the cost of running a model and the risk of wrong answers? Who should have it?
26. **Which AI.** It runs on a local model (Ollama), any OpenAI-compatible server, or Claude. Is sending survey data to a cloud AI acceptable, or must AI stay local?

### Look and feel
27. **The theme.** The post-office lobby styling (marble, bronze, brass, Cinzel inscriptions) is a strong look. Does it suit the audience, or should there be a plainer, faster "accessible" theme option?
28. **Welcome page.** The cinematic glass map and door entrance plays every time someone opens `/`. Is it charming, or something people will want to skip after the first visit?
29. **Branding.** The app uses an original post-horn emblem, not the USPS logo. Is official USPS branding allowed, and wanted? Using it needs permission.

### Security and monitoring (just added; see `docs/SECURITY.md`)
30. **Overall level.** The app now has:
    - sign-in limits;
    - stronger passwords;
    - server-side sessions with a 60-minute idle timeout;
    - security headers;
    - upload limits;
    - a tamper-evident activity log.

    Is that the right level for who uses it (question 1)? Is anything too strict for daily use?
31. **Idle timeout.** People are signed out after 60 minutes without a click. Too short, too long, or right?
32. **How much the activity log records.** It records every sign-in, page visit, control used, data change, AI prompt and download, with the user's IP address. Is that much monitoring appropriate? Do users need to be told (a notice at sign-in)?
33. **Keeping AI prompts.** The log stores the text of what people ask the AI assistant. Is that acceptable, or should prompts be left out?
34. **Retention.** Activity is kept for 365 days. Should that be shorter, longer, or set by a records policy?
35. **Who sees the log.** Administrators and root can read all activity, including each other's. Should administrators' own activity be visible only to root?
36. **Network access.** The dashboard is shared on the local network by default (`HOST=0.0.0.0`) over plain HTTP. Should it be limited to the one PC, or put behind HTTPS?

---

## Part 2: More functionality

### Writing reports in the dashboard
37. **A built-in report editor.** Should users be able to write reports in the dashboard: a rich text editor with headings, formatting, live charts and tables dropped in from the data, and AI drafting help? If yes:
    - **Storage.** Reports need to be saved per user. Is there a limit on how many reports, or how much space, each person gets?
    - **Versions.** Should every save keep a version that can be restored, like the data versions?
    - **Sharing.** Private by default? Shareable with named people, a role, or everyone?
    - **Working together.** Should more than one person edit at the same time (real-time co-editing), or one at a time with a lock?
    - **Comments.** Should readers be able to comment on a report?
    - **Approval.** Should a report go through review before it's "published", like data changes?
    - **Live or frozen.** When the data changes, should a report's charts update, or stay frozen as they were when it was written? Frozen is usually right for anything that was sent out.
    - **Export.** PDF only, or also Word and PowerPoint?
    - **Templates.** Should there be report templates (monthly summary, topic brief)?
    - **Images.** Should users be able to upload their own images? That means more storage, and scanning the files.
38. **Or a lighter option.** Would it be enough to add notes and annotations to the existing PDF builder, instead of a full editor?

### Saving, sharing and staying informed
39. **Saved views.** Should users be able to save a chart with its filters and return to it later, or pin it to a personal home page?
40. **Personal dashboards.** Should people build their own page of charts, or is the curated Topics page enough?
41. **Share links.** A link to a specific chart or view for a signed-in colleague? Public links for people without an account? Public links need extra security work.
42. **Embedding.** Should charts be embeddable in other websites or intranet pages?
43. **Notifications.** Should the app send email or in-app alerts? For example "your request was approved", "a request needs your review", "new data was published".
44. **Scheduled reports.** Should a report be emailed automatically, for example monthly? This needs an email server.
45. **Data alerts.** Should users be able to set an alert like "tell me when bill payments by mail drop below X%"?

### Data
46. **Downloads.** Should users be able to download the numbers behind any chart or table (CSV or Excel)? For which roles?
47. **An API.** Should other systems be able to read the data through an API, with access keys?
48. **More datasets.** Should the app support datasets beyond the HDS, each with its own tables and topics?
49. **A data dictionary.** Should there be a glossary explaining each measure, its source and its caveats?
50. **Bulk import.** A way to load a whole new annual report at once, instead of table by table?
51. **Comments on data.** Should analysts be able to attach notes to a number, such as "methodology changed in 2015"?

### Accounts and security
52. **Two-step sign-in (MFA)** for administrators and root, or for everyone?
53. **Single sign-on.** Sign in with the organisation's existing accounts (Microsoft Entra ID / Active Directory, Google) instead of separate passwords?
54. **Password reset by email,** instead of asking an administrator?
55. **Sign-in notice** (a "this system is monitored" banner), as government systems usually require?
56. **Exporting the activity log** to an external monitoring system (a SIEM such as Splunk or Microsoft Sentinel)?
57. **Backups.** Automatic, scheduled backups of accounts, data versions, requests and the activity log? Where to, and how many to keep?
58. **Admin settings page.** Should administrators change settings (idle timeout, retention, AI model) in the dashboard instead of the `.env` file?

### Experience
59. **The 3D museum view.** On hold; see `docs/MUSEUM_PLAN.md`. Is it still wanted? Should it come before or after the items above?
60. **Phones and tablets.** Should the dashboard be fully usable on a phone, or is desktop enough?
61. **Accessibility.** Should the app be formally tested and certified against WCAG 2.1 AA / Section 508 (screen readers, keyboard-only use, contrast)?
62. **Help.** A guided first-visit tour, help pages, or tooltips explaining each page?
63. **Search.** A single search box across tables, topics, reports and requests?
64. **Languages.** Is English enough, or is Spanish (or another language) needed?
65. **Dark mode or a plain theme** alongside the marble one?
66. **Usage statistics for admins.** Which pages and charts are used most, so effort goes where it counts? The activity log already has the raw data.

### Running it
67. **Hosting.** Should it move from one Windows PC to a proper server or the cloud, with HTTPS and a real domain name?
68. **Uptime.** Does it need to stay up if the PC restarts (run as a Windows service), or is starting it by hand fine?
69. **Updates.** How should new versions be deployed and tested before going live? Is a separate test copy needed?
70. **Cost of AI.** If the AI uses a paid service, should there be a monthly budget or per-user limits?

---

## How to use the answers

- **Part 0** sets the level for everything else. For a small internal tool, many Part 2 items can be "No".
- **Part 1** items marked **Change** or **Remove** become cleanup work.
- **Part 2 "Yes"** items become a backlog, sorted by value and effort, before any building starts.
