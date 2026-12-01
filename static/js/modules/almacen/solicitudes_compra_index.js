(function () {
  "use strict";

  const root = document.querySelector(".almacen-solicitudes-page");
  if (!root) return;

  const search = root.querySelector("[data-live-search]");
  const rows = Array.from(root.querySelectorAll("[data-solicitud-row]"));
  const localEmpty = root.querySelector("[data-local-empty]");
  const visibleCount = root.querySelector("[data-visible-count]");
  const filterSearchValue = root.querySelector("[data-filter-search-value]");

  const normalize = (value) => String(value || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("es-MX")
    .trim();

  function updateVisibleCount(total) {
    if (!visibleCount) return;
    visibleCount.textContent = `${total} ${total === 1 ? "visible" : "visibles"}`;
  }

  function filterLoadedRows() {
    const query = normalize(search?.value);
    let visible = 0;

    rows.forEach((row) => {
      const matches = !query || normalize(row.dataset.searchText).includes(query);
      row.hidden = !matches;
      if (matches) visible += 1;
    });

    if (localEmpty) localEmpty.hidden = rows.length === 0 || visible > 0;
    if (filterSearchValue && search) filterSearchValue.value = search.value.trim();
    updateVisibleCount(visible);
  }

  if (search) search.addEventListener("input", filterLoadedRows);
  filterLoadedRows();
})();
