(function () {
    "use strict";

    const SUFIJO_TITULO = " | SiPREs";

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

    publicarTitulo();
    window.addEventListener("pageshow", publicarTitulo);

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
