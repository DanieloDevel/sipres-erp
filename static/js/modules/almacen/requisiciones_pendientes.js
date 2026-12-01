(function initAlmacenRequisiciones(globalScope) {
    "use strict";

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
        const tokens = normalizeText(queryValue).split(" ").filter(Boolean);
        return tokens.every((token) => searchableText.includes(token));
    }

    function initialize(root) {
        if (!root || typeof root.querySelector !== "function") return null;

        const page = root.querySelector("[data-almacen-requisiciones]");
        if (!page) return null;

        const input = page.querySelector("#almacenRequisicionesSearch");
        const list = page.querySelector("#almacenRequisicionesList");
        if (!input || !list || input.dataset.localSearchReady === "true") return null;

        const cards = Array.from(list.querySelectorAll("[data-almacen-requisicion][data-search]"));
        const emptyState = page.querySelector("#almacenRequisicionesLocalEmpty");
        const count = page.querySelector("#almacenRequisicionesSearchCount");
        const status = page.querySelector("#almacenRequisicionesSearchStatus");

        function applyFilter() {
            const query = input.value;
            const hasQuery = normalizeText(query).length > 0;
            let visible = 0;

            cards.forEach((card) => {
                const searchableValue = card.getAttribute("data-search") || card.textContent || "";
                const matches = matchesQuery(searchableValue, query);
                card.hidden = !matches;
                if (matches) visible += 1;
            });

            const hasNoMatches = hasQuery && cards.length > 0 && visible === 0;
            if (emptyState) emptyState.hidden = !hasNoMatches;

            if (count) {
                count.textContent = hasQuery
                    ? `${visible} de ${cards.length} requisiciones visibles`
                    : `${cards.length} requisiciones cargadas`;
            }

            if (status) {
                status.textContent = hasNoMatches
                    ? "No hay coincidencias locales; Enter consulta el servidor."
                    : "Filtra al escribir; Enter consulta el servidor.";
            }

            return { total: cards.length, visible };
        }

        input.dataset.localSearchReady = "true";
        input.addEventListener("input", applyFilter);
        input.addEventListener("search", applyFilter);
        applyFilter();

        return { input, list, applyFilter };
    }

    const publicApi = Object.freeze({ normalizeText, matchesQuery, initialize });

    if (typeof module !== "undefined" && module.exports) {
        module.exports = publicApi;
    }

    if (globalScope && typeof globalScope === "object") {
        globalScope.AlmacenRequisiciones = publicApi;
    }

    if (typeof document !== "undefined") {
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", () => initialize(document), { once: true });
        } else {
            initialize(document);
        }
    }
}(typeof window !== "undefined" ? window : globalThis));
