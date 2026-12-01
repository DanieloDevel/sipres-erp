(function initProyectosResultadosAlmacen(globalScope) {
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

        const input = root.querySelector("#proyectosResultadosSearch");
        const list = root.querySelector("#proyectosResultadosList");
        if (!input || !list || input.dataset.localSearchReady === "true") return null;

        const cards = Array.from(list.querySelectorAll("[data-proyectos-resultado][data-search]"));
        const emptyState = root.querySelector("#proyectosResultadosLocalEmpty");
        const count = root.querySelector("#proyectosResultadosSearchCount");
        const status = root.querySelector("#proyectosResultadosSearchStatus");

        function applyFilter() {
            const query = input.value;
            let visible = 0;

            cards.forEach((card) => {
                const matches = matchesQuery(card.getAttribute("data-search") || card.textContent || "", query);
                card.hidden = !matches;
                if (matches) visible += 1;
            });

            const hasQuery = normalizeText(query).length > 0;
            const hasNoMatches = hasQuery && cards.length > 0 && visible === 0;

            if (emptyState) emptyState.hidden = !hasNoMatches;
            if (count) {
                count.textContent = hasQuery
                    ? `${visible} de ${cards.length} visibles`
                    : `${cards.length} visibles`;
            }
            if (status) {
                status.textContent = hasNoMatches
                    ? "No se encontraron resultados de Almacén con ese criterio."
                    : `${visible} de ${cards.length} resultados visibles.`;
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
        globalScope.ProyectosResultadosAlmacen = publicApi;
    }

    if (typeof document !== "undefined") {
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", () => initialize(document), { once: true });
        } else {
            initialize(document);
        }
    }
}(typeof window !== "undefined" ? window : globalThis));
