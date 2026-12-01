(() => {
    "use strict";

    const page = document.querySelector(".paqueteria-index-page");
    if (!page) return;

    const input = page.querySelector("[data-live-search]");
    if (!input) return;

    const rows = Array.from(page.querySelectorAll("[data-paquete-row]"));
    const count = page.querySelector("[data-visible-count]");
    const localEmpty = page.querySelector("[data-local-empty]");
    const filterSearch = page.querySelector("[data-filter-search-value]");

    const normalize = (value) => String(value ?? "")
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .toLocaleLowerCase("es-MX")
        .replace(/\s+/g, " ")
        .trim();

    const update = () => {
        const terms = normalize(input.value).split(" ").filter(Boolean);
        let visible = 0;

        for (const row of rows) {
            const text = normalize(row.getAttribute("data-search-text"));
            const matches = terms.every((term) => text.includes(term));
            row.hidden = !matches;
            if (matches) visible += 1;
        }

        if (count) count.textContent = `${visible} visible${visible === 1 ? "" : "s"}`;
        if (localEmpty) localEmpty.hidden = rows.length === 0 || visible > 0;
        if (filterSearch) filterSearch.value = input.value;
    };

    input.addEventListener("input", update);
    input.addEventListener("search", update);
    update();
})();
