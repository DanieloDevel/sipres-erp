(function initVentasCatalogo(globalScope) {
    "use strict";

    const DESCRIPTION_LIMIT = 150;

    function normalizeDescription(value) {
        return String(value ?? "").replace(/\s+/g, " ").trim();
    }

    function summarizeDescription(value, limit = DESCRIPTION_LIMIT) {
        const normalized = normalizeDescription(value);
        const characters = Array.from(normalized);

        if (characters.length <= limit) {
            return normalized;
        }

        return `${characters.slice(0, limit).join("")}...`;
    }

    function applyDescriptionSummaries(root) {
        if (!root || typeof root.querySelectorAll !== "function") return;

        root.querySelectorAll(".ventas-catalogo-description").forEach((element) => {
            const fullText = normalizeDescription(element.getAttribute("title") || element.textContent);
            element.textContent = summarizeDescription(fullText);
            element.setAttribute("title", fullText);
        });
    }

    function initializeCopyButtons(root) {
        if (!root || typeof root.querySelectorAll !== "function") return;

        root.querySelectorAll(".js-copy-to-clipboard").forEach((button) => {
            if (button.dataset.copyReady === "true") return;

            button.dataset.copyReady = "true";
            button.addEventListener("click", () => {
                const text = button.dataset.copyText || "";
                const clipboard = globalScope?.navigator?.clipboard;

                if (!text || !clipboard || typeof clipboard.writeText !== "function") return;

                clipboard.writeText(text).then(() => {
                    const originalHtml = button.innerHTML;
                    button.innerHTML = '<i class="bi bi-check2" aria-hidden="true"></i>';
                    button.classList.add("is-copied");

                    globalScope.setTimeout(() => {
                        button.innerHTML = originalHtml;
                        button.classList.remove("is-copied");
                    }, 1200);
                }).catch(() => {
                    // El catálogo sigue siendo utilizable si el navegador bloquea el portapapeles.
                });
            });
        });
    }

    function initialize(root) {
        applyDescriptionSummaries(root);
        initializeCopyButtons(root);
    }

    const publicApi = Object.freeze({
        DESCRIPTION_LIMIT,
        normalizeDescription,
        summarizeDescription,
        applyDescriptionSummaries,
        initializeCopyButtons,
        initialize,
    });

    if (typeof module !== "undefined" && module.exports) {
        module.exports = publicApi;
    }

    if (globalScope && typeof globalScope === "object") {
        globalScope.VentasCatalogoIndex = publicApi;
    }

    if (typeof document !== "undefined") {
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", () => initialize(document), { once: true });
        } else {
            initialize(document);
        }
    }
}(typeof window !== "undefined" ? window : globalThis));
