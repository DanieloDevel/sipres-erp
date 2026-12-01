/* Almacén / Orden de preparación UI 2.0.
   Solo filtros de presentación. No modifica datos ni dispara acciones POST. */
(function () {
  "use strict";
  function normalize(value) {
    return String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
  }
  function init(page) {
    if (page.dataset.ordenUi2Ready === "1") return;
    const search = page.querySelector(".orden-ui2-search");
    const rows = Array.from(page.querySelectorAll(".orden-ui2-row"));
    const count = page.querySelector(".orden-ui2-results");
    const empty = page.querySelector(".orden-ui2-empty");
    const filter = page.querySelector(".orden-ui2-status-filter");
    const apply = page.querySelector(".orden-ui2-filter-apply");
    const reset = page.querySelector(".orden-ui2-filter-reset");
    const clear = page.querySelector(".orden-ui2-clear");
    const badge = page.querySelector(".orden-ui2-filter-badge");
    if (!search || !filter || !count) return;
    page.dataset.ordenUi2Ready = "1";
    let status = "todos";
    function redraw() {
      const query = normalize(search.value);
      let visible = 0;
      for (const row of rows) {
        const matchesSearch = !query || normalize(row.dataset.ordenBusqueda).includes(query);
        const matchesStatus = status === "todos" ||
          (status === "preparar" && row.dataset.ordenPreparar === "si") ||
          (status === "compra" && row.dataset.ordenCompra === "si") ||
          (status === "omitido" && row.dataset.ordenOmitido === "si");
        const show = matchesSearch && matchesStatus;
        row.hidden = !show;
        if (show) visible++;
      }
      count.textContent = visible + " de " + rows.length + " partidas visibles";
      if (empty) empty.hidden = visible !== 0;
      if (clear) clear.hidden = !query && status === "todos";
      if (badge) { badge.hidden = status === "todos"; badge.textContent = "1"; }
    }
    search.addEventListener("input", redraw);
    if (apply) apply.addEventListener("click", function () { status = filter.value; redraw(); });
    if (reset) reset.addEventListener("click", function () { status = "todos"; filter.value = "todos"; redraw(); });
    if (clear) clear.addEventListener("click", function () { status = "todos"; filter.value = "todos"; search.value = ""; redraw(); search.focus(); });
    redraw();
  }
  function scan() { document.querySelectorAll(".orden-preparacion-ui2").forEach(init); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", scan);
  else scan();
  document.addEventListener("sipres:tab-loaded", scan);
  document.addEventListener("worktabs:loaded", scan);
})();
