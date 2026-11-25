/* AI assistant page, in the browser.
 *
 * - Enter sends the message (Shift+Enter starts a new line).
 * - A suggestion button puts its text in the box; a follow-up under a reply (.ai-follow) is sent at once.
 * - The chat log stays scrolled to the newest message as steps arrive.
 */
(function () {
  function setValue(box, text) {
    // The box is a React-controlled textarea: set it through the native setter so Dash sees the change.
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
    setter.call(box, text);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  }

  document.addEventListener("keydown", (event) => {
    const box = event.target;
    if (box.id !== "ai-input" || event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    const send = document.getElementById("ai-send");
    if (send && !send.disabled) setTimeout(() => send.click(), 60); // after Dash has the typed value
  });

  document.addEventListener("click", (event) => {
    const box = document.getElementById("ai-input");
    const follow = event.target.closest("#ai-log .ai-follow");
    const send = document.getElementById("ai-send");
    if (follow && box && send && !send.disabled) {
      setValue(box, follow.dataset.tip || follow.textContent);
      setTimeout(() => send.click(), 60); // after Dash has the value
      return;
    }
    const tip = event.target.closest(".ai-tip");
    if (!tip || !box) return;
    setValue(box, tip.dataset.tip || tip.textContent);
    box.focus();
  });

  let last = 0;
  new MutationObserver(() => {
    const log = document.getElementById("ai-log");
    if (!log) return;
    const size = log.scrollHeight;
    if (size !== last) {
      last = size;
      log.scrollTop = size;
    }
  }).observe(document.documentElement, { childList: true, subtree: true });
})();
