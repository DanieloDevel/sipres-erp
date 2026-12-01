(function initExpedientesIndex(globalScope) {
    "use strict";

    const DESCRIPTION_LIMIT = 150;
    const DESCRIPTION_SELECTOR = ".ventas-expedientes-origin-summary[title]";

    function normalizeDescription(value) {
        return String(value ?? "")
            .replace(/\s+/g, " ")
            .trim();
    }

    function summarizeDescription(value, limit = DESCRIPTION_LIMIT) {
        const full = normalizeDescription(value);
        const characters = Array.from(full);
        const truncated = characters.length > limit;

        return {
            full,
            truncated,
            visible: truncated
                ? `${characters.slice(0, limit).join("")}...`
                : full,
        };
    }

    function applyDescriptionSummaries(rootDocument) {
        const root = rootDocument || document;
        const descriptions = Array.from(root.querySelectorAll(DESCRIPTION_SELECTOR));

        descriptions.forEach((description) => {
            const summary = summarizeDescription(description.getAttribute("title"));
            description.textContent = summary.visible;
            description.setAttribute("title", summary.full);
        });

        return descriptions.length;
    }

    const publicApi = Object.freeze({
        DESCRIPTION_LIMIT,
        normalizeDescription,
        summarizeDescription,
        applyDescriptionSummaries,
    });

    if (typeof module !== "undefined" && module.exports) {
        module.exports = publicApi;
    }

    if (globalScope && typeof globalScope === "object") {
        globalScope.SipresExpedientesIndex = publicApi;
    }

    if (typeof document !== "undefined") {
        if (document.readyState === "loading") {
            document.addEventListener(
                "DOMContentLoaded",
                () => applyDescriptionSummaries(document),
                { once: true }
            );
        } else {
            applyDescriptionSummaries(document);
        }
    }
}(typeof window !== "undefined" ? window : globalThis));
