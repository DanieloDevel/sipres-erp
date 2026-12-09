(function initVentasCotizaciones(globalScope) {
    "use strict";

    const TABLES = Object.freeze([{
        table: "#ventasCotizacionesTable",
        empty: "#ventasCotizacionesLocalEmpty",
        wrap: "#ventasCotizacionesTableWrap",
        pending: "#ventasPendientesCount",
        tracking: "#ventasSeguimientoCount",
    }]);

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
        const wrap = root.querySelector(config.wrap);
        const rows = table ? Array.from(table.querySelectorAll("tbody tr[data-search]")) : [];
        const totals = { pending: 0, tracking: 0 };
        const counts = { pending: 0, tracking: 0 };
        let visible = 0;
        rows.forEach((row) => {
            const kind = row.getAttribute("data-kind");
            const matches = matchesQuery(row.getAttribute("data-search") || row.textContent || "", query);
            row.hidden = !matches;
            if (kind in totals) totals[kind] += 1;
            if (matches) {
                visible += 1;
                if (kind in counts) counts[kind] += 1;
            }
        });
        const hasQuery = normalizeText(query).length > 0;
        const hasNoMatches = rows.length > 0 && visible === 0;
        if (emptyState) emptyState.hidden = !hasNoMatches;
        if (wrap) wrap.hidden = hasNoMatches;
        for (const [kind, label] of [["pending", "pendientes"], ["tracking", "en seguimiento"]]) {
            const count = root.querySelector(config[kind]);
            if (count) count.textContent = hasQuery
                ? `${counts[kind]} de ${totals[kind]} ${label}`
                : `${totals[kind]} ${label}`;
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

    function initializeVersions(root) {
        const element = root.querySelector("#ventasVersionesModal");
        const BootstrapModal = globalScope.bootstrap?.Modal;
        if (!element || !BootstrapModal || element.dataset.versionsReady === "true") return;
        element.dataset.versionsReady = "true";
        const modal = BootstrapModal.getOrCreateInstance(element);
        const status = element.querySelector("[data-versiones-status]");
        const body = element.querySelector("[data-versiones-body]");
        const fallback = element.querySelector("[data-versiones-fallback]");
        let controller = null;
        let trigger = null;
        let generation = 0;
        function clear() {
            generation += 1;
            controller?.abort();
            controller = null;
            body.replaceChildren();
            body.removeAttribute("aria-busy");
            status.textContent = "";
            fallback.hidden = true;
            fallback.removeAttribute("href");
        }
        element.addEventListener("hide.bs.modal", clear);
        element.addEventListener("hidden.bs.modal", () => {
            if (trigger?.isConnected) trigger.focus();
            trigger = null;
        });
        root.addEventListener("click", async (event) => {
            const link = event.target.closest?.("a[data-ventas-versiones-trigger]");
            if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            const url = new URL(link.href, globalScope.location.href);
            if (url.origin !== globalScope.location.origin) return;
            event.preventDefault();
            clear();
            const current = generation;
            trigger = link;
            fallback.href = url.href;
            controller = new AbortController();
            const signal = controller.signal;
            status.textContent = "Cargando versiones de la cotización…";
            body.setAttribute("aria-busy", "true");
            modal.show(link);
            try {
                const response = await globalScope.fetch(url.href, {credentials: "same-origin", redirect: "error", cache: "no-store", signal});
                if (current !== generation) return;
                if (!response.ok) {
                    if (response.status === 403) {
                        status.textContent = "No tienes autorización para consultar estas versiones.";
                        return;
                    }
                    throw new Error("Respuesta no disponible");
                }
                if (!response.headers.get("Content-Type")?.includes("text/html")) throw new Error("Formato inesperado");
                const html = await response.text();
                if (current !== generation) return;
                const parsed = new DOMParser().parseFromString(html, "text/html");
                const fragment = parsed.querySelector("[data-ventas-versiones-content]");
                if (!fragment) throw new Error("Historial no disponible");
                // Solo se incorpora el bloque de historial de la misma ruta protegida.
                const content = root.importNode(fragment, true);
                for (const action of content.querySelectorAll("a[data-ventas-version-action]")) {
                    const actionUrl = new URL(action.getAttribute("href"), url.href);
                    if (actionUrl.origin !== url.origin) throw new Error("Enlace inesperado");
                    // Desde el modal, Volver en el editor debe regresar al listado.
                    actionUrl.searchParams.set("origen", "cotizaciones");
                    action.href = actionUrl.href;
                }
                body.replaceChildren(content);
                status.textContent = "";
            } catch (error) {
                if (current !== generation || signal.aborted) return;
                status.textContent = "No fue posible cargar las versiones. Cierra e inténtalo de nuevo, o abre la vista completa.";
                fallback.hidden = false;
            } finally {
                if (current === generation) body.removeAttribute("aria-busy");
            }
        });
    }

    function initializePage(root) {
        initialize(root);
        initializeVersions(root);
    }

    const publicApi = Object.freeze({
        TABLES,
        normalizeText,
        matchesQuery,
        applyTableFilter,
        initialize,
        initializeVersions,
    });

    if (typeof module !== "undefined" && module.exports) {
        module.exports = publicApi;
    }

    if (globalScope && typeof globalScope === "object") {
        globalScope.VentasCotizacionesIndex = publicApi;
    }

    if (typeof document !== "undefined") {
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", () => initializePage(document), { once: true });
        } else {
            initializePage(document);
        }
    }
}(typeof window !== "undefined" ? window : globalThis));
