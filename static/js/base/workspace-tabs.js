document.addEventListener("DOMContentLoaded", () => {
    const tabsContainer = document.getElementById("workspaceTabs");
    const bodyContainer = document.getElementById("workspaceBody");

    if (!tabsContainer || !bodyContainer) return;

    const SUFIJO_TITULO = " | SiPREs";

    function limpiarTitulo(value) {
        const titulo = String(value || "").replace(/\s+/g, " ").trim();
        if (!titulo || titulo.toLowerCase() === "sipres") return "";
        return titulo.endsWith(SUFIJO_TITULO)
            ? titulo.slice(0, -SUFIJO_TITULO.length).trim()
            : titulo;
    }

    function tituloDocumento(titulo) {
        return `${limpiarTitulo(titulo) || "Mi Espacio"}${SUFIJO_TITULO}`;
    }

    const tituloInicialDocumento = limpiarTitulo(document.title);

    function actualizarTituloDocumento(tab) {
        const titulo = limpiarTitulo(
            tab?.dataset.title
            || tab?.querySelector("span:not(.workspace-tab-close)")?.textContent
        );
        document.title = tituloDocumento(titulo);
    }

    function actualizarTituloTab(tabId, title) {
        const titulo = limpiarTitulo(title);
        if (!titulo) return;

        const tab = document.querySelector(`.workspace-tab[data-tab-id="${tabId}"]`);
        if (!tab) return;

        tab.dataset.title = titulo;
        const titleNode = tab.querySelector("span:not(.workspace-tab-close)");
        if (titleNode) titleNode.textContent = titulo;
        if (tab.classList.contains("active")) actualizarTituloDocumento(tab);
        saveOpenTabs();
    }

    function normalizeTabId(value) {
        return value
            .toLowerCase()
            .replaceAll("/", "-")
            .replaceAll(" ", "-")
            .replace(/[^a-z0-9-_]/g, "");
    }

    function activateTab(tabId) {
        document.querySelectorAll(".workspace-tab").forEach((tab) => {
            tab.classList.toggle("active", tab.dataset.tabId === tabId);
        });

        document.querySelectorAll(".workspace-panel").forEach((panel) => {
            panel.classList.toggle("active", panel.dataset.panelId === tabId);
        });

        sessionStorage.setItem("sipres_active_tab", tabId);
        actualizarTituloDocumento(
            document.querySelector(`.workspace-tab[data-tab-id="${tabId}"]`)
        );
    }

    function saveOpenTabs() {
        const tabs = [];

        document.querySelectorAll(".workspace-tab[data-url]").forEach((tab) => {
            tabs.push({
                id: tab.dataset.tabId,
                title: tab.dataset.title,
                url: tab.dataset.url,
                icon: tab.dataset.icon || "bi-circle"
            });
        });

        sessionStorage.setItem("sipres_open_tabs", JSON.stringify(tabs));
    }

    function closeTab(tabId) {
        if (tabId === "mi-espacio") return;

        const tab = document.querySelector(`.workspace-tab[data-tab-id="${tabId}"]`);
        const panel = document.querySelector(`.workspace-panel[data-panel-id="${tabId}"]`);

        const wasActive = tab?.classList.contains("active");

        tab?.remove();
        panel?.remove();

        saveOpenTabs();

        if (wasActive) {
            const lastTab = document.querySelector(".workspace-tab:last-child");
            activateTab(lastTab?.dataset.tabId || "mi-espacio");
        }
    }

    function bindTabEvents(tab) {
        tab.addEventListener("click", (event) => {
            if (event.target.closest(".workspace-tab-close")) {
                closeTab(tab.dataset.tabId);
                return;
            }

            if (tab.dataset.stale === "true") {
                const panel = document.querySelector(
                    `.workspace-panel[data-panel-id="${tab.dataset.tabId}"]`
                );
                const iframe = panel?.querySelector("iframe");
                if (iframe) iframe.src = tab.dataset.url;
                tab.dataset.stale = "false";
                tab.classList.remove("is-stale");
            }

            activateTab(tab.dataset.tabId);
        });
    }

    function createTab({ id, title, url, icon, reload = false }) {
        const existingTab = document.querySelector(`.workspace-tab[data-tab-id="${id}"]`);

        if (existingTab) {
            const existingPanel = document.querySelector(
                `.workspace-panel[data-panel-id="${id}"]`
            );
            const existingIframe = existingPanel?.querySelector("iframe");

            if (existingTab.dataset.url !== url || reload) {
                existingTab.dataset.url = url;
                existingTab.dataset.title = title;
                existingTab.dataset.icon = icon;

                const titleNode = existingTab.querySelector("span:not(.workspace-tab-close)");
                const iconNode = existingTab.querySelector("i");
                if (titleNode) titleNode.textContent = title;
                if (iconNode) iconNode.className = `bi ${icon}`;
                if (existingIframe) existingIframe.src = url;

                existingTab.dataset.stale = "false";
                existingTab.classList.remove("is-stale");

                saveOpenTabs();
            }

            activateTab(id);
            return;
        }

        const tab = document.createElement("button");
        tab.className = "workspace-tab";
        tab.type = "button";
        tab.dataset.tabId = id;
        tab.dataset.title = title;
        tab.dataset.url = url;
        tab.dataset.icon = icon;

        const tabIcon = document.createElement("i");
        tabIcon.className = `bi ${icon}`;
        const tabTitle = document.createElement("span");
        tabTitle.textContent = title;
        const closeButton = document.createElement("span");
        closeButton.className = "workspace-tab-close";
        closeButton.title = "Cerrar";
        const closeIcon = document.createElement("i");
        closeIcon.className = "bi bi-x";
        closeButton.appendChild(closeIcon);
        tab.append(tabIcon, tabTitle, closeButton);

        const panel = document.createElement("section");
        panel.className = "workspace-panel";
        panel.dataset.panelId = id;

        const iframe = document.createElement("iframe");
        iframe.src = url;
        iframe.dataset.tabId = id;

        panel.appendChild(iframe);

        tabsContainer.appendChild(tab);
        bodyContainer.appendChild(panel);

        bindTabEvents(tab);

        activateTab(id);
        saveOpenTabs();
    }

    /*
     * API pública para componentes que crean accesos dinámicamente
     * (por ejemplo, la campanita de notificaciones). Los enlaces del
     * sidebar se enlazan al cargar el DOM, pero una notificación aparece
     * después mediante polling y debe poder abrirse dentro del workspace.
     */
    window.sipresOpenWorkspaceTab = function ({ id, title, url, icon, reload = false }) {
        if (!url) return;

        let safeUrl;
        try {
            const resolvedUrl = new URL(url, window.location.origin);
            if (resolvedUrl.origin !== window.location.origin) return;
            safeUrl = `${resolvedUrl.pathname}${resolvedUrl.search}${resolvedUrl.hash}`;
        } catch (error) {
            return;
        }

        const safeTitle = title || "SiPREs";
        const safeIcon = /^bi-[a-z0-9-]+$/i.test(icon || "")
            ? icon
            : "bi-circle";
        const safeId = normalizeTabId(id || safeTitle);

        createTab({
            id: safeId,
            title: safeTitle,
            url: safeUrl,
            icon: safeIcon,
            reload
        });
    };

    window.sipresMarkWorkspaceTabStale = function (tabId) {
        const safeId = normalizeTabId(tabId || "");
        const tab = document.querySelector(`.workspace-tab[data-tab-id="${safeId}"]`);
        if (!tab) return;

        tab.dataset.stale = "true";
        tab.classList.add("is-stale");
        tab.title = "Hay información nueva. Se actualizará al abrir esta pestaña.";
    };

    window.addEventListener("message", function (event) {
        if (event.origin !== window.location.origin) return;

        if (event.data?.type === "sipres:embedded-title") {
            const iframe = Array.from(document.querySelectorAll(".workspace-panel iframe"))
                .find((item) => item.contentWindow === event.source);
            if (iframe?.dataset.tabId) {
                actualizarTituloTab(iframe.dataset.tabId, event.data.title);
            }
            return;
        }

        if (event.data?.type !== "sipres:open-workspace-tab") return;

        const tab = event.data.tab || {};
        window.sipresOpenWorkspaceTab({
            id: tab.id,
            title: tab.title,
            url: tab.url,
            icon: tab.icon,
            reload: tab.reload !== false
        });
    });

    document.querySelectorAll(".workspace-tab").forEach((tab) => {
        if (tab.dataset.tabId === "mi-espacio" && tituloInicialDocumento) {
            tab.dataset.title = tituloInicialDocumento;
            const titleNode = tab.querySelector("span:not(.workspace-tab-close)");
            if (titleNode) titleNode.textContent = tituloInicialDocumento;
        } else if (!tab.dataset.title) {
            tab.dataset.title = limpiarTitulo(
                tab.querySelector("span:not(.workspace-tab-close)")?.textContent
            ) || "Mi Espacio";
        }
        bindTabEvents(tab);
    });

    document.querySelectorAll("[data-open-tab='true']").forEach((link) => {
        link.addEventListener("click", (event) => {
            event.preventDefault();

            const title = link.dataset.tabTitle;
            const url = link.dataset.tabUrl;
            const icon = link.dataset.tabIcon || "bi-circle";
            const id = normalizeTabId(link.dataset.tabId || title);

            createTab({ id, title, url, icon, reload: true });
        });
    });

    const savedTabs = JSON.parse(sessionStorage.getItem("sipres_open_tabs") || "[]");

    savedTabs.forEach((tab) => {
        createTab(tab);
    });

    const activeTab = sessionStorage.getItem("sipres_active_tab");

    if (activeTab) {
        activateTab(activeTab);
    } else {
        activateTab("mi-espacio");
    }
});
