"""The privacy notice at /privacy: what the dashboard records about the people who use it, why, for how long, and who sees it.

Public (no sign-in needed), because people should be able to read it before signing in; the sign-in page and
the account menu link to it. It's plain HTML outside Dash, like the sign-in page, rendered with Jinja autoescape.

The notice is built from the running settings rather than written by hand, so it can't drift from what the app
does: retention periods, whether the sign-in cookie outlives the browser, whether Google sign-in or Drive is on,
and where AI requests go (no AI, a model on this computer, a model server elsewhere, or an external service).
PRIVACY_CONTACT names who to contact; SIGNIN_NOTICE replaces the short monitoring notice on the sign-in page.
Keep `docs/SECURITY_MODEL.md` (section 12, data leaving the server) and this page in step.
"""
from __future__ import annotations

from urllib.parse import urlsplit

from dash import Dash
from flask import render_template_string

from ai import providers
from dashboard.components import FONT_CSS, brand_logo_src
from dashboard.config import Settings

UPDATED = "23 November 2026"  # change when the notice's wording changes (not for settings: those fill themselves in)
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def ai_destination(provider: providers.Provider | None = None) -> str:
    """Where AI requests go, in a sentence for the notice (never naming internal server addresses)."""
    provider = provider or providers.get_provider()
    if provider.name == "none":
        return "AI features are turned off, so nothing is sent to an AI model."
    if provider.name == "anthropic":
        return ("AI requests go to Anthropic's Claude service, an external company, under the terms your organization has agreed "
                "with it. What is sent: your request, earlier messages in the conversation, your display name and role, and the "
                "data the assistant reads to answer (published tables, files you attach, the names of your saved files and your "
                "change requests).")
    host = (urlsplit(provider.base_url).hostname or "").lower()
    if host in LOOPBACK_HOSTS:
        return "AI requests are answered by a model running on the same computer as the dashboard. Nothing is sent elsewhere."
    return ("AI requests go to a model server run by this dashboard's administrators, on another computer. What is sent: your request, "
            "earlier messages in the conversation, your display name and role, and the data the assistant reads to answer.")


def _days(days: int, what: str = "") -> str:
    """'365 days' or 'until it is deleted' for a retention setting of 0."""
    return f"{days:,} days" if days > 0 else (what or "indefinitely")


def notice_context(cfg: Settings, provider: providers.Provider | None = None) -> dict:
    """Everything the notice template needs, from the settings (separate from rendering so tests can check it)."""
    return {
        "app_name": cfg.app_name,
        "contact": cfg.privacy_contact or "an administrator of this dashboard",
        "audit_days": _days(cfg.audit_retention_days, "indefinitely (no automatic deletion is set)"),
        "uploads_days": _days(cfg.uploads_retention_days, "until an administrator or root deletes them"),
        "text_log": bool(cfg.audit_text_log),
        "remember": cfg.session_remember,
        "session_hours": cfg.session_hours,
        "idle_minutes": cfg.session_idle_minutes,
        "google_login": cfg.google_login,
        "google_drive": cfg.google_configured,
        "ai": ai_destination(provider),
        "cookie": cfg.session_cookie_name,
        "updated": UPDATED,
    }


def init_app(app: Dash, cfg: Settings) -> None:
    """Register the public /privacy route (require_login lets it through: it's in auth.PUBLIC_PATHS)."""

    @app.server.get("/privacy")
    def privacy():
        """The privacy notice."""
        logo, logo_alt = brand_logo_src()
        return render_template_string(PAGE, font_css=FONT_CSS, logo=logo, logo_alt=logo_alt, **notice_context(cfg))


PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Privacy notice · {{ app_name }}</title>
  <link rel="icon" href="/_favicon.ico">
  <link rel="stylesheet" href="{{ font_css }}">
  <link rel="stylesheet" href="/assets/styles.css">
  <link rel="stylesheet" href="/assets/auth.css">
</head>
<body class="auth-body">
  <main class="auth-wrap privacy-wrap">
    <div class="auth-brand">
      <img class="auth-mark" src="{{ logo }}" alt="{{ logo_alt }}">
      <div><div class="auth-app">{{ app_name }}</div><div class="auth-tag">Household Diary Study archive</div></div>
    </div>
    <article class="privacy-card">
      <h1>Privacy notice</h1>
      <p class="privacy-meta">Last updated {{ updated }}. The details below come from this dashboard's current settings.</p>

      <p>{{ app_name }} shows tables from the United States Postal Service's Household Diary Study reports. Those tables are
      survey totals, not information about you. This notice is about the information the dashboard keeps about the people
      who <em>use</em> it: staff with accounts. Questions, or requests to see, correct or delete your information, go to
      {{ contact }}.</p>

      <h2>What is recorded, and why</h2>
      <table>
        <thead><tr><th>What</th><th>Why</th><th>How long</th></tr></thead>
        <tbody>
          <tr><td>Your account: username, display name, role, email address if you sign in with Google, when you last signed in. Your password is stored only as a one-way hash.</td>
              <td>To sign you in and decide which pages you can use.</td><td>Until your account is deleted.</td></tr>
          <tr><td>Your sign-ins: network (IP) address, browser, and when each session started and was last used.</td>
              <td>To keep sessions secure, end them on request, and spot misuse.</td><td>30 days after the session ends.</td></tr>
          <tr><td>Failed sign-in attempts: when each happened, with a scrambled fingerprint of the username tried and of the network address (the fingerprint can't be turned back into either).</td>
              <td>To stop password guessing: after too many failures, signing in is paused for a few minutes.</td><td>15 minutes, and cleared whenever the dashboard restarts.</td></tr>
          <tr><td>An activity record: each sign-in (and failed attempt), page you open, and control you use, with your network address and browser. Only <strong>which</strong> button or box you used is recorded, never what you type into it.</td>
              <td>Security and accountability: administrators review it to investigate problems, and it shows who proposed and approved every change to the data.</td>
              <td>{{ audit_days }}{% if text_log %}, in the dashboard and in a copy kept as a text file on the server{% endif %}.</td></tr>
          <tr><td>Requests to the AI assistant (on its page or in the pop-up chat on any page): the first 2,000 characters of each request (500 for "explain" questions), the names and fingerprints of files you attach, which page, tab and table, graph or report page you asked from (never the numbers on it), each step the assistant takes, when you stop a task, and the changes it prepared that you saved or submitted. Also the
            questions you ask on the Dashboard's What if tab and what you ask the AI to show on Make a graph. A table you paste or
            upload on Make a graph stays in your browser while the page is open (only an upload's file name is logged) and isn't stored unless you save the graph to My files.</td>
              <td>So that anything the assistant does can be traced to what was asked, and to investigate attempts to misuse it.</td><td>{{ audit_days }}.</td></tr>
          <tr><td>Your 👍 / 👎 rating of an AI answer: the rating, which conversation and answer it was, which tools the assistant used and whether it flagged any numbers. Never the answer's text.</td>
              <td>So the dashboard's administrators can see which answers go wrong and improve the assistant (they can match a rating to the request it answered, which is logged as above).</td><td>{{ audit_days }}.</td></tr>
          <tr><td>Your latest message in each AI conversation, and any change the assistant held back until you said so (such as "submit request #12 for review"); also changes it has prepared for you to save.</td>
              <td>So that a short "yes" confirms only what you were actually asked, never something the AI suggested on its own, and so your Save button can make the change it prepared.</td>
              <td>In the server's memory only: 12 hours, or until the dashboard restarts.</td></tr>
          <tr><td>Files you upload to propose data, and files you attach to the AI assistant.</td>
              <td>So reviewers can check where proposed data came from, and so the assistant can read them.</td><td>{{ uploads_days }}.</td></tr>
          <tr><td>Your saved files (My files): reports, charts, graph drafts and spreadsheets.</td>
              <td>Your own storage. Only you can open them.</td><td>Until you delete them. If your account is deleted, they move to the GraveYard (below).</td></tr>
          <tr><td>Your Dashboard layout: which cards you chose, their order, size and style (never anything you typed).</td>
              <td>So your Dashboard looks the way you arranged it. Only your account can see or change it.</td>
              <td>Until you reset it to the default, or your account is deleted (it is then deleted too).</td></tr>
          <tr><td>Reports you publish to the Report Library: the PDF, its title and summary, and your username as its author.</td>
              <td>So everyone with an account can read them, and knows who wrote them.</td>
              <td>Until an administrator or root deletes them. You can take your own report out of the library; it is then kept, hidden, with the reason.</td></tr>
          <tr><td>Change requests you write or review, and their comments.</td>
              <td>The record of how the published data changed.</td><td>Kept as part of the data's history; drafts and rejected requests until their author deletes them.</td></tr>
        </tbody>
      </table>
      <p>When an account is deleted, its saved files and AI attachments are moved to the <strong>GraveYard</strong>, a holding area
      only administrators and root can open, where they are kept until an administrator or root deletes them. Its Google Drive
      connection is ended and its Dashboard layout is deleted. Its reports in the Report Library stay published under its name, and its entries in the activity
      record and in the history of published changes are kept, because they are the evidence of what happened.</p>

      <h2>Cookies and browser storage</h2>
      <ul>
        <li><strong>One cookie</strong>, <code>{{ cookie }}</code>, keeps you signed in. It is strictly necessary, can't be read by the
        page's scripts, and is never sent to other sites. {% if remember %}It is kept for {{ session_hours }} hours, even if you close the browser.{% else %}It is deleted when you close the browser.{% endif %}
        {% if idle_minutes %}Your sign-in also ends after {{ idle_minutes }} minutes without activity.{% endif %}</li>
        <li><strong>Session storage</strong> in your browser tab holds page state such as your AI assistant conversation (shared by its
        page and the pop-up chat), whether the pop-up is open, whether the sidebar shows page names, and chart choices. It is cleared when you sign out or your session ends, and when you close the tab.</li>
        <li><strong>Local storage</strong> holds one preference: whether the table picker plays sounds. The PDF viewer keeps nothing in your browser.</li>
        <li>There are <strong>no</strong> advertising, analytics or tracking cookies, and pages load nothing from other sites (fonts are served by the dashboard itself).</li>
      </ul>

      <h2>Who can see it</h2>
      <ul>
        <li><strong>Administrators</strong> can read the activity record and see who is signed in. Reviewers see the change requests sent to them, and read reports published to the Report Library.</li>
        <li><strong>Everyone with an account</strong> can read the reports you publish to the Report Library.</li>
        <li><strong>Nobody else</strong> can open your saved files, including administrators through the dashboard, unless your account is deleted and they move to the GraveYard.</li>
        <li><strong>AI:</strong> {{ ai }}</li>
        {% if google_login or google_drive %}
        <li><strong>Google:</strong>{% if google_login %} if you sign in with Google, Google confirms your identity to the dashboard.{% endif %}{% if google_drive %} If you connect Google Drive, the dashboard can see only the files it saves there, and only when you choose to save one.{% endif %} Google handles that information under its own privacy policy.</li>
        {% endif %}
        <li>Nothing is sold or used for advertising.</li>
      </ul>

      <h2>Your choices</h2>
      <ul>
        <li>Open, download or delete your saved files on <em>My files</em>{% if google_drive %}, and disconnect Google Drive there at any time{% endif %}.</li>
        <li>Change your password under <em>My account</em>.</li>
        <li>Ask {{ contact }} to see the information held about you, correct it, or delete your account.</li>
      </ul>
      <a class="privacy-back" href="/">Back to the dashboard</a>
    </article>
  </main>
</body>
</html>
"""
