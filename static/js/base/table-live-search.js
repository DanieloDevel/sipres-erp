(function initSipresTableLiveSearch(globalScope) {
    "use strict";

    const INPUT_SELECTOR = "[data-sipres-live-search]";
    const INITIALIZED_ATTRIBUTE = "data-sipres-live-search-ready";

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

    function resolveElement(selector, rootDocument) {
        if (!selector) return null;

        try {
            return rootDocument.querySelector(selector);
        } catch (error) {
            return null;
        }
    }

    function initializeInput(input, rootDocument) {
        if (!input || input.hasAttribute(INITIALIZED_ATTRIBUTE)) return null;

        const targetSelector = input.getAttribute("data-sipres-live-search-target");
        const table = resolveElement(targetSelector, rootDocument);
        if (!table) return null;

        const emptyState = resolveElement(
            input.getAttribute("data-sipres-live-search-empty"),
            rootDocument
        );
        const status = resolveElement(
            input.getAttribute("data-sipres-live-search-status"),
            rootDocument
        );
        const resultLabel = input.getAttribute("data-sipres-live-search-label") || "registros";

        function getRows() {
            return Array.from(table.querySelectorAll("tbody tr[data-search]"));
        }

        function applyFilter() {
            const rows = getRows();
            const query = input.value;
            let visibleCount = 0;

            rows.forEach((row) => {
                const searchableValue = row.getAttribute("data-search") || row.textContent || "";
                const matches = matchesQuery(searchableValue, query);
                row.hidden = !matches;
                if (matches) visibleCount += 1;
            });

            const hasQuery = normalizeText(query).length > 0;
            const hasNoMatches = hasQuery && rows.length > 0 && visibleCount === 0;

            if (emptyState) emptyState.hidden = !hasNoMatches;

            if (status) {
                status.textContent = hasNoMatches
                    ? `No se encontraron ${resultLabel} con ese criterio.`
                    : `${visibleCount} de ${rows.length} ${resultLabel} visibles en esta página.`;
            }

            input.dispatchEvent(new CustomEvent("sipres:table-live-search", {
                bubbles: true,
                detail: {
                    query,
                    total: rows.length,
                    visible: visibleCount,
                    target: targetSelector,
                },
            }));
        }

        input.setAttribute(INITIALIZED_ATTRIBUTE, "true");
        input.addEventListener("input", applyFilter);
        input.addEventListener("search", applyFilter);
        applyFilter();

        return { input, table, applyFilter };
    }

    function initializeAll(root) {
        if (!root || typeof root.querySelectorAll !== "function") return [];
        const rootDocument = root.ownerDocument || root;

        return Array.from(root.querySelectorAll(INPUT_SELECTOR))
            .map((input) => initializeInput(input, rootDocument))
            .filter(Boolean);
    }

    const publicApi = Object.freeze({
        normalizeText,
        matchesQuery,
        initializeInput,
        initializeAll,
    });

    if (typeof module !== "undefined" && module.exports) {
        module.exports = publicApi;
    }

    if (globalScope && typeof globalScope === "object") {
        globalScope.SipresTableLiveSearch = publicApi;
    }

    if (typeof document !== "undefined") {
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", () => initializeAll(document), { once: true });
        } else {
            initializeAll(document);
        }
    }
}(typeof window !== "undefined" ? window : globalThis));
