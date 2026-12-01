(function initComprasCotizacionesListados(globalScope) {
    "use strict";

    function normalizeText(value) {
        return String(value || "")
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .toLocaleLowerCase("es-MX")
            .replace(/\s+/g, " ")
            .trim();
    }

    function matchesQuery(searchableValue, queryValue) {
        const searchableText = normalizeText(searchableValue);
        const tokens = normalizeText(queryValue).split(" ").filter(Boolean);
        return tokens.every((token) => searchableText.includes(token));
    }

    function initializeForm(form) {
        if (!form || form.dataset.localSearchReady === "true") return null;

        const root = form.closest(".compras-cotizaciones-list-page") || document;
        const input = form.querySelector("[data-live-search-input]");
        const table = root.querySelector("[data-live-search-table]");
        if (!input || !table) return null;

        const emptyState = root.querySelector("[data-live-search-empty]");
        const count = root.querySelector("[data-live-search-count]");
        const status = form.querySelector("[data-live-search-status]");

        function applyFilter() {
            const rows = Array.from(table.querySelectorAll("tbody tr[data-search]"));
            const query = input.value;
            let visible = 0;

            rows.forEach((row) => {
                const searchableValue = row.getAttribute("data-search") || row.textContent || "";
                const matches = matchesQuery(searchableValue, query);
                row.hidden = !matches;
                if (matches) visible += 1;
            });

            const hasQuery = normalizeText(query).length > 0;
            const hasNoMatches = hasQuery && rows.length > 0 && visible === 0;

            if (emptyState) emptyState.hidden = !hasNoMatches;
            if (count) {
                count.textContent = hasQuery ? `${visible} de ${rows.length} visibles` : `${rows.length} visibles`;
            }
            if (status) {
                status.textContent = hasNoMatches
                    ? "No se encontraron coincidencias entre los registros cargados."
                    : `${visible} de ${rows.length} registros visibles en esta página.`;
            }

            return { total: rows.length, visible };
        }

        form.dataset.localSearchReady = "true";
        input.addEventListener("input", applyFilter);
        input.addEventListener("search", applyFilter);
        applyFilter();

        return { form, input, table, applyFilter };
    }

    function initialize(root) {
        if (!root || typeof root.querySelectorAll !== "function") return [];
        return Array.from(root.querySelectorAll("[data-compras-live-search]"))
            .map(initializeForm)
            .filter(Boolean);
    }

    const publicApi = Object.freeze({ normalizeText, matchesQuery, initializeForm, initialize });

    if (typeof module !== "undefined" && module.exports) module.exports = publicApi;
    if (globalScope && typeof globalScope === "object") globalScope.ComprasCotizacionesListados = publicApi;

    if (typeof document !== "undefined") {
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", () => initialize(document), { once: true });
        } else {
            initialize(document);
        }
    }
}(typeof window !== "undefined" ? window : globalThis));
