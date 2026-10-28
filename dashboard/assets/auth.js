/* Accounts, in the browser.
 *
 * - When the session ends (expired, signed out elsewhere, password reset or account
 *   disabled), the server answers Dash's requests with 401; go to the login page,
 *   coming back to this page after signing in.
 * - Close the top-bar account menu on picking an item or clicking elsewhere.
 */
(function () {
  const realFetch = window.fetch;
  let leaving = false;
  window.fetch = function (...args) {
    return realFetch.apply(this, args).then((resp) => {
      if (resp.status === 401 && !leaving) {
        leaving = true;
        window.location.assign("/login?next=" + encodeURIComponent(window.location.pathname + window.location.search));
      }
      return resp;
    });
  };

  document.addEventListener("click", (event) => {
    document.querySelectorAll("details.account-menu[open]").forEach((menu) => {
      if (!menu.contains(event.target) || event.target.closest(".account-item")) menu.open = false;
    });
  });
})();
