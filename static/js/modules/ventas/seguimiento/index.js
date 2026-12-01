(() => {
    "use strict";

    const DESCRIPTION_LIMIT = 150;

    function normalizeWhitespace(value) {
        return String(value ?? "").replace(/\s+/g, " ").trim();
    }

    function compactDescriptions(root) {
        root.querySelectorAll("[data-full-description]").forEach((description) => {
            const fullText = normalizeWhitespace(
                description.getAttribute("data-full-description") || description.textContent
            ) || "Sin descripción";
            const isTruncated = fullText.length > DESCRIPTION_LIMIT;

            description.textContent = isTruncated
                ? `${fullText.slice(0, DESCRIPTION_LIMIT)}…`
                : fullText;
            description.setAttribute("data-full-description", fullText);

            if (isTruncated) {
                description.title = fullText;
                description.setAttribute("aria-label", fullText);
            } else {
                description.removeAttribute("title");
                description.removeAttribute("aria-label");
            }
        });
    }

    function bindVisibleCounter(root) {
        const search = root.getElementById("seguimiento-q");
        const status = root.getElementById("seguimientoLiveStatus");

        if (!search || !status) return;

        const serverTotal = Number.parseInt(status.dataset.serverTotal || "0", 10);

        search.addEventListener("sipres:table-live-search", (event) => {
            const detail = event.detail || {};
            const visible = Number(detail.visible || 0);
            const loaded = Number(detail.total || 0);
            const hasQuery = normalizeWhitespace(detail.query).length > 0;

            if (hasQuery && visible === 0) {
                status.textContent = "No se encontraron servicios en esta página.";
                return;
            }

            const serverSuffix = serverTotal > loaded
                ? ` · ${serverTotal} resultados filtrados en el servidor.`
                : ".";
            status.textContent = `${visible} de ${loaded} servicios visibles en esta página${serverSuffix}`;
        });
    }

    function initialize() {
        compactDescriptions(document);
        bindVisibleCounter(document);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initialize, { once: true });
    } else {
        initialize();
    }
})();
