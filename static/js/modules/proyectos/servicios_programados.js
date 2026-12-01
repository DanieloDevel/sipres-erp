(function initServiciosProgramadosLiveSearch() {
    "use strict";

    const input = document.getElementById("buscar-servicio");
    const list = document.getElementById("programados-lista");
    const localEmpty = document.getElementById("programados-local-empty");
    const status = document.getElementById("programados-search-status");

    if (!input || !list) return;

    const items = Array.from(list.querySelectorAll("[data-programados-item][data-search]"));

    function normalizeText(value) {
        return String(value || "")
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .toLocaleLowerCase("es-MX")
            .replace(/\s+/g, " ")
            .trim();
    }

    function applyFilter() {
        const query = normalizeText(input.value);
        const tokens = query.split(" ").filter(Boolean);
        let visible = 0;

        items.forEach((item) => {
            const searchableText = normalizeText(item.dataset.search || item.textContent);
            const matches = tokens.every((token) => searchableText.includes(token));

            item.hidden = !matches;
            if (matches) visible += 1;
        });

        const hasLocalEmpty = tokens.length > 0 && items.length > 0 && visible === 0;
        if (localEmpty) localEmpty.hidden = !hasLocalEmpty;

        if (status) {
            status.textContent = items.length
                ? `${visible} de ${items.length} servicios visibles en esta página.`
                : "No hay servicios cargados en esta página.";
        }
    }

    input.addEventListener("input", applyFilter);
    input.addEventListener("search", applyFilter);
    applyFilter();
}());
