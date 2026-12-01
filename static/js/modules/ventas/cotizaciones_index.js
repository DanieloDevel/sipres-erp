(function initVentasCotizaciones(globalScope) {
    "use strict";

    const TABLES = Object.freeze([
        {
            table: "#ventasPendientesTable",
            empty: "#ventasPendientesLocalEmpty",
            count: "#ventasPendientesCount",
        },
        {
            table: "#ventasSeguimientoTable",
            empty: "#ventasSeguimientoLocalEmpty",
            count: "#ventasSeguimientoCount",
        },
    ]);

    function normalizeText(value) {
        return String(value ?? "")
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .toLocaleLowerCase("es-MX")
            .replace(/\s+/g, " ")
            .trim();
    }

    function matchesQuery(searchableValue, queryValue) {
        const searchableText = normalizeText(searchableValue);
        const queryTokens = normalizeText(queryValue).split(" ").filter(Boolean);
        return queryTokens.every((token) => searchableText.includes(token));
    }

    function applyTableFilter(config, query, root) {
        const table = root.querySelector(config.table);
        const emptyState = root.querySelector(config.empty);
        const count = root.querySelector(config.count);
        const rows = table ? Array.from(table.querySelectorAll("tbody tr[data-search]")) : [];
        let visible = 0;

        rows.forEach((row) => {
            const matches = matchesQuery(row.getAttribute("data-search") || row.textContent || "", query);
            row.hidden = !matches;
            if (matches) visible += 1;
        });

        const hasQuery = normalizeText(query).length > 0;
        const hasNoMatches = hasQuery && rows.length > 0 && visible === 0;

        if (emptyState) emptyState.hidden = !hasNoMatches;
        if (count) {
            count.textContent = hasQuery
                ? `${visible} de ${rows.length} visibles`
                : `${rows.length} visibles`;
        }

        return { total: rows.length, visible };
    }

    function initialize(root) {
        if (!root || typeof root.querySelector !== "function") return null;

        const input = root.querySelector("#ventasCotizacionesSearch");
        if (!input || input.dataset.localSearchReady === "true") return null;

        function applyFilter() {
            return TABLES.map((config) => applyTableFilter(config, input.value, root));
        }

        input.dataset.localSearchReady = "true";
        input.addEventListener("input", applyFilter);
        input.addEventListener("search", applyFilter);
        applyFilter();

        return { input, applyFilter };
    }

    const publicApi = Object.freeze({
        TABLES,
        normalizeText,
        matchesQuery,
        applyTableFilter,
        initialize,
    });

    if (typeof module !== "undefined" && module.exports) {
        module.exports = publicApi;
    }

    if (globalScope && typeof globalScope === "object") {
        globalScope.VentasCotizacionesIndex = publicApi;
    }

    if (typeof document !== "undefined") {
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", () => initialize(document), { once: true });
        } else {
            initialize(document);
        }
    }
}(typeof window !== "undefined" ? window : globalThis));
