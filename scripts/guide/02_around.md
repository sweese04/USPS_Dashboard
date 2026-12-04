# Getting around {#part-around}

<p class="intro">How to sign in, what your role lets you do, and how every page is laid out. Once you know one page, you know them all.</p>

## Signing in {#signing-in}

Everyone signs in at `/login` with a username and password. When Google sign-in is switched on, a **Sign in with Google** button appears too (or replaces the password form, if the install uses Google only). The sign-in page carries a short monitoring notice and a link to the public **privacy notice**.

![The sign-in page, with the monitoring notice and the link to the privacy notice.](screenshots/deck/login.png 0,0,1440,900)

### What to know about your sign-in

- **Sessions live on the server.** Signing out really ends the session, and tells the browser to clear what the dashboard kept in it (such as your AI conversation).
- **An hour without a click signs you out** (`SESSION_IDLE_MINUTES`, default 60). A sign-in lasts at most 12 hours.
- **Closing the browser signs you out**, unless the install sets `SESSION_REMEMBER=true`.
- **Wrong passwords are throttled.** Five wrong passwords for one username from one address lock it for five minutes; also 20 for a name from anywhere, or 30 from one address, in 15 minutes.
- **Passwords** need at least 10 characters, can't be a common password, and can't contain the username. They are stored only as salted scrypt hashes.
- **A password reset, role change, disable or lock** signs that account out everywhere at once.
- **First run:** with no accounts yet, `/login` opens a page that creates the root account. For safety it works only from the computer running the dashboard.

## Roles: what each account can do {#roles}

Every account has exactly one of five roles. A role is just a bundle of permissions, and the server checks the permission on every page and every button press.

| Role | Who it's for | What it adds |
|---|---|---|
| **Viewer** | People who read the results | The Dashboard (Outlook, Topics, My dashboard), every Topics graph's page, the Report Library and viewer, Reports (without AI write-ups), My files, Data versions, and the **Explain** pop-up, which answers questions about what's on screen with no tools |
| **Analyst** | People who work with the data | Trends, Data Quality, the AI assistant and AI write-ups, What if, Make a graph, Add data and Requests: proposing changes |
| **Reviewer** | People who check others' work | Everything an analyst can, plus approving or rejecting **other people's** requests, and marking user reports as reviewed |
| **Administrator** | IT staff | Manages viewer, analyst and reviewer accounts, unlocks accounts, reads the activity log, manages the Report Library and GraveYard. Sees the analyst pages but **doesn't propose or approve data changes** (separation of duties) |
| **Root** | The owner of the install | Everything, including managing administrators, approving any request (even its own, for one-person installs; logged), rolling the data back, and adding annual reports |

### The thirteen permissions

| Permission | Viewer | Analyst | Reviewer | Admin | Root |
|---|---|---|---|---|---|
| `explore`: open the Dashboard, Topics, Library, Reports, My files | ● | ● | ● | ● | ● |
| `explain`: the Explain pop-up (no tools) | ● | ● | ● | ● | ● |
| `publish`: publish a PDF to the Library's user reports | ● | ● | ● | ● | ● |
| `workspace`: Trends, Data Quality and the other analyst pages |  | ● | ● | ● | ● |
| `ai`: the AI assistant, write-ups, What if |  | ● | ● | ● | ● |
| `contribute`: Make a graph, Add data, Requests, propose changes |  | ● | ● |  | ● |
| `review`: approve or reject other people's requests |  |  | ● |  | ● |
| `manage_users`: accounts below administrator |  |  |  | ● | ● |
| `audit`: read the activity log, end sessions |  |  |  | ● | ● |
| `manage_library`: remove reports, the GraveYard |  |  |  | ● | ● |
| `manage_admins`: administrator and root accounts |  |  |  |  | ● |
| `rollback`: switch the live data to an earlier version |  |  |  |  | ● |
| `publish_annual`: add an annual report to the Library |  |  |  |  | ● |

> **Why roles can't be faked.** The sidebar shows only the pages your account can open, but hiding a link is never the only protection: the server checks the permission for every page and every callback, and an account never even receives the code map for pages it can't open.

## The shell: sidebar, top bar and the parts of every page {#shell}

<div class="two">

![The sidebar with its names shown (press » to open it). Five groups, thirteen pages.](screenshots/deck/tour/nav_expanded.png 0,0,248,700 w=62)

<div>

### The sidebar

The sidebar is an icon rail down the left. Press **»** at the top to show the page names; the choice is remembered while the tab is open. Its five groups:

- **Explore:** Dashboard, Trends, Report Library
- **AI:** AI assistant
- **Workspace:** My files, Reports, Data Quality
- **Data changes:** Requests, Make a graph, Add data, Data versions
- **Administration:** Users, Activity log

You see only the pages your role can open. Three more kinds of page are reached from others: a page for **each Topics graph** (from the Dashboard's Topics tab), the **PDF viewer** (from any source link), and **My account** (from the account menu).

</div>
</div>

### The top bar

- **Data v0002** (the version chip): which published version of the data you're looking at. Click it to open **Data versions**. When someone publishes a new version, a banner says "New data was published" within 30 seconds; **Refresh now** (or **Refresh data**) loads it.
- **Refresh data:** reloads the current page's data.
- **The account menu:** My account, the privacy notice, and Sign out. Reviewers also get an alert here when a user report is waiting to be read.

### The parts of every page

Every page is built the same way:

1. **The sidebar** on the left.
2. **The top bar**, with the data version, Refresh data and your account menu.
3. **A header** with one sentence on what the page is for.
4. **A tab bar.** The first tab is always the working view; the last, **About**, explains the page step by step in numbered, folded sections (click a heading to open it). Tabs keep your place: `?tab=` in the address opens a tab directly.
5. **Sources under every chart and table:** the report, the table and the page each number was printed on, with **Open at page N**, which opens the PDF in the dashboard's own viewer, in the same tab.
6. **The Ask AI button**, at the bottom right of every page: the AI pop-up, which knows which page, tab and table you have open.
7. **A plain warning** wherever older numbers were converted into the newer FY2024/FY2025 report layout.

![A Topics graph's page: header, tabs, the chart, its source line and the Ask AI button.](screenshots/deck/topic_bills.png 0,0,1440,1000)

### Handy controls

- **Ctrl+K** opens the search overlay (the "command hub") on any picker: type to find a table, graph or row among thousands.
- **Hover** over any chart for the exact figures; most charts have a chart-type switch (line, bar, dots, area, step).
- **Save to My files** beside a chart keeps it, live and zoomable, in your private storage.
- **Sortable tables:** click a column heading to sort by it.

## Map of every page and tab {#page-map}

Thirteen pages in the sidebar, 59 tabs between them, plus the pages reached from elsewhere.

| Page | Address | Who can open it | Tabs |
|---|---|---|---|
| **Dashboard** (home) | `/dashboard` | Everyone | Outlook · Topics · My dashboard · What if (Analyst+) · About |
| **Topics graph** (one per graph) | `/topics/<id>` | Everyone | Trend · Numbers & sources · Printed & converted · Forecast working · Write-up & PDF · About this graph |
| **Trends** | `/trends` | Analyst, Reviewer, Admin, Root | Insights · All series · Over time · Values · Category tracker · As printed · About |
| **Report Library** | `/library` | Everyone | Annual reports · User reports · Awaiting review (reviewers) · Removed (admins) · Template · Publish · About |
| **PDF viewer** | `/viewer` | Everyone | (one view: the PDF or spreadsheet, with Back and Full screen) |
| **AI assistant** | `/assistant` | Analyst, Reviewer, Admin, Root | (one view: the chat, full size) |
| **My files** | `/files` | Everyone | Files · Google Drive (when set up) · About |
| **Reports** | `/reports` | Everyone (AI write-ups: Analyst+) | Build a report · About |
| **Data Quality** | `/quality` | Analyst, Reviewer, Admin, Root | Issues · Revisions · Issue types · About |
| **Requests** | `/requests` | Analyst, Reviewer, Root | To review (reviewers) · My requests · All requests · About |
| **Make a graph** | `/builder` | Analyst, Reviewer, Root | Make a graph · About |
| **Add data** | `/add-data` | Analyst, Reviewer, Root | Source · Data · Details & matches · Check & submit · About |
| **Data versions** | `/versions` | Everyone (roll back: Root) | History · Roll back · About |
| **Users** | `/users` | Admin, Root | Accounts · Add account · Change account · Locked · GraveYard · About roles |
| **Activity log** | `/audit` | Admin, Root | Events · Signed in now · Log integrity & export · About |
| **My account** | `/account` | Everyone | Profile · Password |
| **Privacy notice** | `/privacy` | Public (no sign-in) | What's collected, how long it's kept, where it goes |
| **Health check** | `/healthz` | Public (`ok` only; details for admins) | For uptime monitors |

Old addresses redirect to their new homes: `/topics` to the Dashboard, `/tables`, `/compare` and `/insights` to Trends, and `/overview` to the Report Library.
