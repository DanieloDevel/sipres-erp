(function () {
    "use strict";

    const SUFIJO_TITULO = " | SiPREs";
    const Navigation = window.SiPREsNavigationContext;
    const navigationEpoch = Number(window.performance?.timeOrigin || Date.now());
    let supplementalContext = {};

    function limpiarTitulo(value) {
        const titulo = String(value || "").replace(/\s+/g, " ").trim();
        if (!titulo || titulo.toLowerCase() === "sipres") return "";
        return titulo.endsWith(SUFIJO_TITULO)
            ? titulo.slice(0, -SUFIJO_TITULO.length).trim()
            : titulo;
    }

    function obtenerTituloPagina() {
        const tituloDocumento = limpiarTitulo(document.title);
        if (tituloDocumento) return tituloDocumento;

        const encabezado = document.querySelector([
            "[data-page-title]",
            ".sipres-page-title",
            ".ui-header h1",
            ".ui-header h2",
            "main h1",
            "main h2",
        ].join(", "));
        return limpiarTitulo(encabezado?.textContent) || "SiPREs";
    }

    function publicarTitulo() {
        const titulo = obtenerTituloPagina();
        document.title = titulo === "SiPREs" ? titulo : `${titulo}${SUFIJO_TITULO}`;

        if (window.parent !== window) {
            window.parent.postMessage(
                { type: "sipres:embedded-title", title: titulo },
                window.location.origin
            );
        }
    }

    function contextoDeclarado() {
        const root = document.documentElement;
        const body = document.body;
        let breadcrumbs = [];
        const rawBreadcrumbs = body?.dataset.sipresBreadcrumbs || root?.dataset.sipresBreadcrumbs;
        if (rawBreadcrumbs) {
            try { breadcrumbs = JSON.parse(rawBreadcrumbs); } catch (_) { breadcrumbs = []; }
        }
        const declaredNode = document.getElementById("sipresNavigationContext");
        let declared = {};
        if (declaredNode?.textContent.trim()) {
            try { declared = JSON.parse(declaredNode.textContent); } catch (_) { declared = {}; }
        }
        const meta = function (name) {
            return document.querySelector(`meta[name="${name}"]`)?.content || "";
        };
        return Object.assign({
            module: body?.dataset.sipresModule || root?.dataset.sipresModule || meta("sipres-navigation-module"),
            section: body?.dataset.sipresSection || root?.dataset.sipresSection || meta("sipres-navigation-section"),
            title: obtenerTituloPagina(),
            canonicalUrl: `${window.location.pathname}${window.location.search}${window.location.hash}`,
            tabId: body?.dataset.sipresTabId || root?.dataset.sipresTabId || meta("sipres-navigation-tab-id"),
            breadcrumbs,
            navigationEpoch,
        }, declared, supplementalContext, { navigationEpoch });
    }

    function publicarContexto() {
        if (window.parent === window || !Navigation) return;
        const context = Navigation.normalizeContext(contextoDeclarado(), {}, window.location.origin);
        window.parent.postMessage({ type: "sipres:navigation-context", context }, window.location.origin);
    }

    function publicarNavegacion() {
        publicarTitulo();
        publicarContexto();
    }

    publicarNavegacion();
    window.addEventListener("pageshow", publicarNavegacion);
    window.addEventListener("popstate", publicarNavegacion);
    window.addEventListener("hashchange", publicarNavegacion);

    ["pushState", "replaceState"].forEach(function (method) {
        const original = window.history?.[method];
        if (typeof original !== "function") return;
        window.history[method] = function () {
            const result = original.apply(this, arguments);
            window.setTimeout(publicarNavegacion, 0);
            return result;
        };
    });

    window.SiPREsPublishNavigationContext = function (context) {
        if (context && typeof context === "object") supplementalContext = context;
        publicarContexto();
    };

document.addEventListener("click", function (event) {
    const link = event.target.closest("[data-open-tab='true']");

    if (!link || window.parent === window) {
        return;
    }

    const url = link.dataset.tabUrl || link.getAttribute("href") || "";
    if (!url) {
        return;
    }

    event.preventDefault();

    window.parent.postMessage(
        {
            type: "sipres:open-workspace-tab",
            tab: {
                id: link.dataset.tabId || link.dataset.tabTitle || "sipres",
                title: link.dataset.tabTitle || link.textContent.trim() || "SiPREs",
                url,
                icon: link.dataset.tabIcon || "bi-circle",
                reload: link.dataset.tabReload !== "false"
            }
        },
        window.location.origin
    );
});
})();
