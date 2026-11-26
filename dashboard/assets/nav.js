/* The sidebar rail (dashboard/layout.py): its » button shows or hides the page names. The choice lives in the "nav-open"
 * store (session storage), so it lasts for the browser tab. Dash loads every asset on every page; this only defines the
 * clientside functions the shell's callbacks name. */
window.dash_clientside = Object.assign({}, window.dash_clientside, {
  shell: {
    toggleNav: function (clicks, open) {
      if (!clicks) { return window.dash_clientside.no_update; }
      return !open;
    },
    navClass: function (open) {
      return open ? "shell nav-open" : "shell";
    },
  },
});
