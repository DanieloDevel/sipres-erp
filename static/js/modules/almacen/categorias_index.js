(() => {
    "use strict";

    const input = document.querySelector("[data-live-search]");
    const rows = Array.from(document.querySelectorAll("[data-categoria-row]"));
    const count = document.querySelector("[data-visible-count]");
    const localEmpty = document.querySelector("[data-local-empty]");
    const filterSearch = document.querySelector("[data-filter-search-value]");

    if (!input) {
        return;
    }

    const normalize = (value) => String(value || "")
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .toLocaleLowerCase("es-MX")
        .replace(/\s+/g, " ")
        .trim();

    const update = () => {
        const term = normalize(input.value);
        let visible = 0;

        rows.forEach((row) => {
            const matches = !term || normalize(row.dataset.searchText).includes(term);
            row.hidden = !matches;
            if (matches) {
                visible += 1;
            }
        });

        if (count) {
            count.textContent = `${visible} visible${visible === 1 ? "" : "s"}`;
        }
        if (localEmpty) {
            localEmpty.hidden = rows.length === 0 || visible !== 0;
        }
        if (filterSearch) {
            filterSearch.value = input.value;
        }
    };

    input.addEventListener("input", update);
    update();
})();
