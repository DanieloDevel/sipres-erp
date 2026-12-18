document.addEventListener("DOMContentLoaded", () => {
    const tabsContainer = document.getElementById("workspaceTabs");
    const bodyContainer = document.getElementById("workspaceBody");

    if (!tabsContainer || !bodyContainer) return;

    const SUFIJO_TITULO = " | SiPREs";
    const Navigation = window.SiPREsNavigationContext;
    const STATE_KEY = Navigation?.STORAGE_KEY || "sipres_workspace_state_v2";
    let activeTabId = "mi-espacio";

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
        tab.title = titulo;
        const titleNode = tab.querySelector("span:not(.workspace-tab-close)");
        if (titleNode) titleNode.textContent = titulo;
        if (tab.classList.contains("active")) actualizarTituloDocumento(tab);
        saveOpenTabs();
    }

    function normalizeTabId(value) {
        return Navigation?.normalizeTabId(value) || String(value || "")
            .toLowerCase().replaceAll("/", "-").replaceAll(" ", "-")
            .replace(/[^a-z0-9-_]/g, "");
    }

    function activateTab(tabId) {
        document.querySelectorAll(".workspace-tab").forEach((tab) => {
            const isActive = tab.dataset.tabId === tabId;
            tab.classList.toggle("active", isActive);
            tab.setAttribute("aria-selected", String(isActive));
            tab.tabIndex = isActive ? 0 : -1;
            if (isActive) {
                tab.scrollIntoView({ block: "nearest", inline: "nearest" });
            }
        });

        document.querySelectorAll(".workspace-panel").forEach((panel) => {
            const isActive = panel.dataset.panelId === tabId;
            panel.classList.toggle("active", isActive);
            panel.setAttribute("aria-hidden", String(!isActive));
        });

        activeTabId = tabId;
        actualizarTituloDocumento(
            document.querySelector(`.workspace-tab[data-tab-id="${tabId}"]`)
        );
        saveOpenTabs();
        document.dispatchEvent(new CustomEvent("sipres:workspace-tab-activated", {
            detail: { tabId }
        }));
    }

    function saveOpenTabs() {
        const tabs = [];

        document.querySelectorAll(".workspace-tab[data-url]").forEach((tab) => {
            let context = {};
            try { context = JSON.parse(tab.dataset.navigationContext || "{}"); } catch (_) { context = {}; }
            tabs.push({
                id: tab.dataset.tabId,
                title: tab.dataset.title,
                url: tab.dataset.url,
                currentUrl: tab.dataset.currentUrl || tab.dataset.url,
                icon: tab.dataset.icon || "bi-circle",
                context,
            });
        });
        sessionStorage.setItem(STATE_KEY, JSON.stringify({
            version: Navigation?.VERSION || 2,
            activeTab: activeTabId,
            tabs,
        }));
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
        tab.title = tab.dataset.title || "Mi Espacio";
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
                if (iframe) iframe.src = tab.dataset.currentUrl || tab.dataset.url;
                tab.dataset.stale = "false";
                tab.classList.remove("is-stale");
            }

            activateTab(tab.dataset.tabId);
        });

        tab.addEventListener("keydown", (event) => {
            const tabs = Array.from(tabsContainer.querySelectorAll(".workspace-tab"));
            const index = tabs.indexOf(tab);
            let destination = null;

            if (event.key === "ArrowRight") destination = tabs[(index + 1) % tabs.length];
            if (event.key === "ArrowLeft") destination = tabs[(index - 1 + tabs.length) % tabs.length];
            if (event.key === "Home") destination = tabs[0];
            if (event.key === "End") destination = tabs[tabs.length - 1];
            if ((event.key === "Delete" || event.key === "Backspace") && tab.dataset.tabId !== "mi-espacio") {
                event.preventDefault();
                closeTab(tab.dataset.tabId);
                document.querySelector(".workspace-tab.active")?.focus();
                return;
            }

            if (!destination) return;
            event.preventDefault();
            activateTab(destination.dataset.tabId);
            destination.focus();
        });
    }

    function sharedContextFromAuthorizedSidebar(url, tabId, preferredModule) {
        if (!Navigation?.sharedFollowContext || tabId !== "seguimiento-servicios") return null;
        const entries = Array.from(document.querySelectorAll(
            '.sidebar-sublink[data-tab-id="seguimiento-servicios"][data-navigation-module]'
        ));
        // La lista procede del sidebar renderizado en servidor para los permisos del usuario.
        // Para una URL directa sin origen previo se prefiere Ventas (dueña de la URL).
        const link = entries.find((item) => item.dataset.navigationModule === preferredModule)
            || entries.find((item) => item.dataset.navigationModule === "ventas") || entries[0];
        if (!link) return null;
        return Navigation.sharedFollowContext(
            url, link.dataset.navigationModule, link.dataset.navigationModuleUrl,
            tabId, window.location.origin
        );
    }

    function createTab({ id, title, url, currentUrl = "", icon, context = null, reload = false }) {
        const safeInitialUrl = Navigation?.safeUrl(url, window.location.origin) || url;
        const safeCurrentUrl = Navigation?.safeUrl(currentUrl || safeInitialUrl, window.location.origin) || safeInitialUrl;
        const existingTab = document.querySelector(`.workspace-tab[data-tab-id="${id}"]`);
        let previousModule = "";
        if (existingTab && !context) {
            try { previousModule = JSON.parse(existingTab.dataset.navigationContext || "{}").module || ""; }
            catch (_) { /* estado previo no válido */ }
        }
        // Al restaurar sessionStorage no se confía en módulos o enlaces que hayan dejado
        // de estar autorizados: se reconstruyen desde las opciones visibles del sidebar.
        const sharedContext = sharedContextFromAuthorizedSidebar(
            safeCurrentUrl, id, context?.module || previousModule
        );
        if (sharedContext) context = sharedContext;

        if (existingTab) {
            const existingPanel = document.querySelector(
                `.workspace-panel[data-panel-id="${id}"]`
            );
            const existingIframe = existingPanel?.querySelector("iframe");

            if (context) {
                existingTab.dataset.navigationContext = JSON.stringify(context);
                existingTab.dataset.module = context.module || "";
                existingTab.dataset.section = context.section || "";
                document.dispatchEvent(new CustomEvent("sipres:workspace-context-updated", {
                    detail: { tabId: id, context }
                }));
            }
            if (existingTab.dataset.currentUrl !== safeCurrentUrl || reload) {
                existingTab.dataset.url = safeInitialUrl;
                existingTab.dataset.currentUrl = safeCurrentUrl;
                existingTab.dataset.title = title;
                existingTab.title = title;
                existingTab.dataset.icon = icon;

                const titleNode = existingTab.querySelector("span:not(.workspace-tab-close)");
                const iconNode = existingTab.querySelector("i");
                if (titleNode) titleNode.textContent = title;
                if (iconNode) iconNode.className = `bi ${icon}`;
                if (existingIframe) existingIframe.src = safeCurrentUrl;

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
        tab.setAttribute("role", "tab");
        tab.setAttribute("aria-selected", "false");
        tab.setAttribute("aria-keyshortcuts", "Delete Backspace");
        tab.tabIndex = -1;
        tab.dataset.tabId = id;
        tab.dataset.title = title;
        tab.dataset.url = safeInitialUrl;
        tab.dataset.currentUrl = safeCurrentUrl;
        tab.dataset.icon = icon;
        if (context) {
            tab.dataset.navigationContext = JSON.stringify(context);
            tab.dataset.module = context.module || "";
            tab.dataset.section = context.section || "";
        }

        const tabIcon = document.createElement("i");
        tabIcon.className = `bi ${icon}`;
        const tabTitle = document.createElement("span");
        tabTitle.textContent = title;
        const closeButton = document.createElement("span");
        closeButton.className = "workspace-tab-close";
        closeButton.title = "Cerrar";
        closeButton.setAttribute("aria-hidden", "true");
        const closeIcon = document.createElement("i");
        closeIcon.className = "bi bi-x";
        closeButton.appendChild(closeIcon);
        tab.append(tabIcon, tabTitle, closeButton);

        const panel = document.createElement("section");
        panel.className = "workspace-panel";
        panel.dataset.panelId = id;
        panel.id = `workspace-panel-${id}`;
        panel.setAttribute("role", "tabpanel");
        tab.setAttribute("aria-controls", panel.id);

        const iframe = document.createElement("iframe");
        iframe.src = safeCurrentUrl;
        iframe.dataset.tabId = id;
        iframe.title = title;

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

    function iframeForSource(source) {
        return Array.from(document.querySelectorAll(".workspace-panel iframe"))
            .find((item) => item.contentWindow === source) || null;
    }

    function updateNavigationContext(iframe, rawContext) {
        const tabId = iframe?.dataset.tabId;
        const tab = tabId && document.querySelector(`.workspace-tab[data-tab-id="${tabId}"]`);
        if (!tab || !tab.isConnected || !Navigation) return;
        let context = Navigation.normalizeContext(rawContext, {
            tabId,
            title: tab.dataset.title,
            canonicalUrl: tab.dataset.currentUrl || tab.dataset.url,
        }, window.location.origin);
        let iframeUrl = "";
        try {
            iframeUrl = Navigation.safeUrl(
                `${iframe.contentWindow.location.pathname}${iframe.contentWindow.location.search}${iframe.contentWindow.location.hash}`,
                window.location.origin
            );
        } catch (_) { return; }
        if (!context.canonicalUrl || !iframeUrl || context.canonicalUrl !== iframeUrl) return;
        let previous = null;
        try { previous = JSON.parse(tab.dataset.navigationContext || "null"); } catch (_) { /* sin contexto previo */ }
        // La vista transversal usa la misma URL para tres áreas. El origen de apertura
        // pertenece a la pestaña; el iframe no puede deducirlo a partir del pathname.
        if (previous && Navigation.retainSharedFollowContext) {
            context = Navigation.retainSharedFollowContext(context, previous, window.location.origin);
        }
        context.tabId = tabId;
        tab.dataset.navigationEpoch = String(context.navigationEpoch || Date.now());
        tab.dataset.currentUrl = context.canonicalUrl;
        tab.dataset.module = context.module;
        tab.dataset.section = context.section;
        tab.dataset.navigationContext = JSON.stringify(context);
        if (context.title) actualizarTituloTab(tabId, context.title);
        saveOpenTabs();
        document.dispatchEvent(new CustomEvent("sipres:workspace-context-updated", {
            detail: { tabId, context }
        }));
    }

    window.sipresGetActiveNavigationContext = function () {
        const tab = document.querySelector(".workspace-tab.active");
        if (!tab) return null;
        try { return JSON.parse(tab.dataset.navigationContext || "null"); } catch (_) { return null; }
    };

    window.sipresGetWorkspaceNavigationState = function () {
        return Navigation?.parseState(sessionStorage.getItem(STATE_KEY), window.location.origin);
    };

    window.sipresNavigateActiveWorkspace = function (url) {
        const safeUrl = Navigation?.safeUrl(url, window.location.origin);
        const tab = document.querySelector(".workspace-tab.active");
        if (!safeUrl || !tab || tab.dataset.tabId === "mi-espacio") return false;
        const iframe = document.querySelector(
            `.workspace-panel[data-panel-id="${tab.dataset.tabId}"] iframe`
        );
        if (!iframe) return false;

        tab.dataset.currentUrl = safeUrl;
        iframe.src = safeUrl;
        saveOpenTabs();
        return true;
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
        const iframes = Array.from(document.querySelectorAll(".workspace-panel iframe"));
        if (Navigation && !Navigation.isTrustedMessage(
            event, window.location.origin, iframes.map((iframe) => iframe.contentWindow)
        )) return;
        if (!Navigation && event.origin !== window.location.origin) return;
        const sourceIframe = iframeForSource(event.source);
        if (!sourceIframe) return;

        if (event.data?.type === "sipres:navigation-context") {
            updateNavigationContext(sourceIframe, event.data.context);
            return;
        }

        if (event.data?.type === "sipres:embedded-title") {
            if (sourceIframe.dataset.tabId) {
                actualizarTituloTab(sourceIframe.dataset.tabId, event.data.title);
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

            const module = link.dataset.navigationModule || "";
            const home = link.dataset.navigationModuleUrl || "";
            const context = Navigation?.sharedFollowContext?.(
                url, module, home, id, window.location.origin
            ) || null;
            createTab({ id, title, url, icon, context, reload: true });
        });
    });

    let savedState = Navigation?.parseState(sessionStorage.getItem(STATE_KEY), window.location.origin);
    if (!savedState) {
        let legacyTabs = [];
        try { legacyTabs = JSON.parse(sessionStorage.getItem("sipres_open_tabs") || "[]"); } catch (_) { legacyTabs = []; }
        savedState = {
            version: Navigation?.VERSION || 2,
            activeTab: sessionStorage.getItem("sipres_active_tab") || "mi-espacio",
            tabs: Array.isArray(legacyTabs) ? legacyTabs : [],
        };
    }

    savedState.tabs.forEach((tab) => {
        createTab(tab);
    });

    const activeTab = savedState.activeTab;

    if (activeTab) {
        activateTab(activeTab);
    } else {
        activateTab("mi-espacio");
    }
    sessionStorage.removeItem("sipres_open_tabs");
    sessionStorage.removeItem("sipres_active_tab");
});
