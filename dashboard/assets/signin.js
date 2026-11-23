/* The sign-in page, in the browser: forget what the last person left in this tab.
 *
 * Pages keep some state in the tab's session storage (the AI assistant's conversation, the open
 * My files folder, chart choices). Anyone on the sign-in page is signed out, so it's cleared
 * here: on a shared computer the next person can't read the previous one's AI chat in the
 * browser's developer tools, or see it after signing in to the same tab. /logout also sends
 * Clear-Site-Data, but browsers honour that only over HTTPS (or on localhost).
 *
 * Dash loads every script in assets/ on its own pages too, so this only acts on a page that
 * asks for it (<body data-clear-storage>, set by the sign-in page).
 */
(function () {
  if (!document.body || !document.body.hasAttribute("data-clear-storage")) return;
  try { window.sessionStorage.clear(); } catch (e) { /* storage blocked: nothing kept to clear */ }
})();
