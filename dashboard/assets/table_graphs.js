// The Graphs tab's cards (dashboard/table_graphs.py) are divs with role="button": Enter or Space on a focused card clicks it,
// which swaps its graph into the big view. Dash loads every asset on every page, so this only acts on .tg-card elements.
(function () {
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Enter" && event.key !== " ") return;
    var card = event.target && event.target.closest ? event.target.closest(".tg-card") : null;
    if (!card || card !== event.target) return;
    event.preventDefault();
    card.click();
  });
})();
