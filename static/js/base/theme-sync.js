(function (global) {
    "use strict";

    const STORAGE_KEY = "sipres_theme";
    const VALID_THEMES = new Set(["light", "dark"]);
    const root = document.documentElement;

    function normalizar(value) {
        const theme = String(value || "").toLowerCase();
        return VALID_THEMES.has(theme) ? theme : "";
    }

    function temaDeclarado() {
        const parentTheme = (function () {
            if (global.parent === global) return "";
            try {
                return normalizar(global.parent.document.documentElement.dataset.bsTheme);
            } catch (_) {
                return "";
            }
        })();
        if (parentTheme) return parentTheme;

        const bootstrapTheme = normalizar(root.dataset.bsTheme);
        if (bootstrapTheme) return bootstrapTheme;
        const legacyTheme = normalizar(root.dataset.theme);
        if (legacyTheme) return legacyTheme;

        try {
            const storedTheme = normalizar(global.localStorage.getItem(STORAGE_KEY));
            if (storedTheme) return storedTheme;
        } catch (_) {
            /* El tema sigue funcionando aunque el almacenamiento esté bloqueado. */
        }

        // SiPREs utiliza el tema claro por defecto.
        // El tema oscuro requiere una selección explícita del usuario.
        return "light";
    }

    function aplicar(theme, options) {
        const normalized = normalizar(theme) || "light";
        root.dataset.bsTheme = normalized;
        root.dataset.theme = normalized;
        root.style.colorScheme = normalized;
        if (document.body) {
            document.body.classList.toggle("theme-dark", normalized === "dark");
        }
        if (options?.persist) {
            try { global.localStorage.setItem(STORAGE_KEY, normalized); } catch (_) { /* opcional */ }
        }
        return normalized;
    }

    function publicar(theme) {
        document.querySelectorAll(".workspace-panel iframe").forEach(function (iframe) {
            iframe.contentWindow?.postMessage(
                { type: "sipres:theme-changed", theme },
                global.location.origin
            );
        });
        document.dispatchEvent(new CustomEvent("sipres:theme-changed", {
            detail: { theme },
        }));
    }

    let currentTheme = aplicar(temaDeclarado());

    document.addEventListener("DOMContentLoaded", function () {
        currentTheme = aplicar(currentTheme);
    });

    if (global.parent === global) {
        new MutationObserver(function () {
            const declared = normalizar(root.dataset.bsTheme) || currentTheme;
            if (declared === currentTheme) return;
            currentTheme = aplicar(declared);
            publicar(currentTheme);
        }).observe(root, { attributes: true, attributeFilter: ["data-bs-theme"] });
    } else {
        global.addEventListener("message", function (event) {
            if (event.origin !== global.location.origin || event.source !== global.parent) return;
            if (event.data?.type !== "sipres:theme-changed") return;
            currentTheme = aplicar(event.data.theme);
        });
    }

    global.addEventListener("storage", function (event) {
        if (event.key !== STORAGE_KEY) return;
        const theme = normalizar(event.newValue);
        if (!theme) return;
        currentTheme = aplicar(theme);
        if (global.parent === global) publicar(currentTheme);
    });

    global.SiPREsTheme = Object.freeze({
        get: function () { return currentTheme; },
        set: function (theme) {
            currentTheme = aplicar(theme, { persist: true });
            if (global.parent === global) publicar(currentTheme);
            return currentTheme;
        },
    });
})(window);
