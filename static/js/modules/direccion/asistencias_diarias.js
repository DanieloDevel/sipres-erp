(() => {
    "use strict";

    const INPUT_SELECTOR = "[data-asistencias-live-search]";
    const ROW_SELECTOR = "[data-asistencia-row]";
    const DAY_SELECTOR = "[data-asistencia-day]";

    function normalizeText(value) {
        const sharedNormalizer = window.SipresTableLiveSearch?.normalizeText;
        if (typeof sharedNormalizer === "function") {
            return sharedNormalizer(value);
        }

        return String(value ?? "")
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .toLocaleLowerCase("es-MX")
            .replace(/\s+/g, " ")
            .trim();
    }

    function matchesQuery(searchableValue, queryValue) {
        const sharedMatcher = window.SipresTableLiveSearch?.matchesQuery;
        if (typeof sharedMatcher === "function") {
            return sharedMatcher(searchableValue, queryValue);
        }

        const searchableText = normalizeText(searchableValue);
        const terms = normalizeText(queryValue).split(" ").filter(Boolean);
        return terms.every((term) => searchableText.includes(term));
    }

    function initializeLiveSearch(root) {
        const input = root.querySelector(INPUT_SELECTOR);
        const status = root.querySelector("[data-asistencias-live-status]");
        const emptyState = root.querySelector("[data-asistencias-live-empty]");

        if (!input || !status || !emptyState) return;

        const rows = Array.from(root.querySelectorAll(ROW_SELECTOR));
        const dayGroups = Array.from(root.querySelectorAll(DAY_SELECTOR));

        function applySearch() {
            const query = input.value;
            const hasQuery = normalizeText(query).length > 0;
            let visibleRows = 0;

            rows.forEach((row) => {
                const searchableValue = row.getAttribute("data-search") || row.textContent || "";
                const matches = matchesQuery(searchableValue, query);
                row.hidden = !matches;
                if (matches) visibleRows += 1;
            });

            dayGroups.forEach((dayGroup) => {
                const hasVisibleRows = Array.from(dayGroup.querySelectorAll(ROW_SELECTOR))
                    .some((row) => !row.hidden);
                dayGroup.hidden = hasQuery && !hasVisibleRows;
            });

            const hasNoLocalMatches = hasQuery && rows.length > 0 && visibleRows === 0;
            emptyState.hidden = !hasNoLocalMatches;

            if (rows.length === 0) {
                status.textContent = "No hay registros cargados con los filtros aplicados.";
            } else if (hasNoLocalMatches) {
                status.textContent = "No se encontraron asistencias en los registros cargados.";
            } else {
                status.textContent = `${visibleRows} de ${rows.length} registros visibles.`;
            }
        }

        input.addEventListener("input", applySearch);
        input.addEventListener("search", applySearch);
        applySearch();
    }

    function initialize() {
        initializeLiveSearch(document);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initialize, { once: true });
    } else {
        initialize();
    }
})();
