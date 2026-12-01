(function initComprasProveedores(globalScope) {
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

    function initialize(root) {
        if (!root || typeof root.querySelector !== "function") return null;

        const input = root.querySelector("#comprasProveedoresSearch");
        const table = root.querySelector("#comprasProveedoresTable");
        if (!input || !table || input.dataset.localSearchReady === "true") return null;

        const emptyState = root.querySelector("#comprasProveedoresLocalEmpty");
        const count = root.querySelector("#comprasProveedoresSearchCount");
        const status = root.querySelector("#comprasProveedoresSearchStatus");

        function applyFilter() {
            const rows = Array.from(table.querySelectorAll("tbody tr[data-search]"));
            const query = input.value;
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
            if (status) {
                status.textContent = hasNoMatches
                    ? "No se encontraron proveedores con ese criterio."
                    : `${visible} de ${rows.length} proveedores visibles en esta página.`;
            }

            return { total: rows.length, visible };
        }

        input.dataset.localSearchReady = "true";
        input.addEventListener("input", applyFilter);
        input.addEventListener("search", applyFilter);
        applyFilter();

        return { input, table, applyFilter };
    }

    const publicApi = Object.freeze({ normalizeText, matchesQuery, initialize });

    if (typeof module !== "undefined" && module.exports) {
        module.exports = publicApi;
    }

    if (globalScope && typeof globalScope === "object") {
        globalScope.ComprasProveedores = publicApi;
    }

    if (typeof document !== "undefined") {
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", () => initialize(document), { once: true });
        } else {
            initialize(document);
        }
    }
}(typeof window !== "undefined" ? window : globalThis));
