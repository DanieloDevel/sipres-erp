document.addEventListener("DOMContentLoaded", () => {
    const tabsContainer = document.getElementById("workspaceTabs");
    const bodyContainer = document.getElementById("workspaceBody");

    if (!tabsContainer || !bodyContainer) return;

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

            activateTab(tab.dataset.tabId);
        });
    }

    function createTab({ id, title, url, icon }) {
        const existingTab = document.querySelector(`.workspace-tab[data-tab-id="${id}"]`);

        if (existingTab) {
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

        tab.innerHTML = `
            <i class="bi ${icon}"></i>
            <span>${title}</span>
            <span class="workspace-tab-close" title="Cerrar">
                <i class="bi bi-x"></i>
            </span>
        `;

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

    document.querySelectorAll(".workspace-tab").forEach((tab) => {
        bindTabEvents(tab);
    });

    document.querySelectorAll("[data-open-tab='true']").forEach((link) => {
        link.addEventListener("click", (event) => {
            event.preventDefault();

            const title = link.dataset.tabTitle;
            const url = link.dataset.tabUrl;
            const icon = link.dataset.tabIcon || "bi-circle";
            const id = normalizeTabId(link.dataset.tabId || title);

            createTab({ id, title, url, icon });
        });
    });

    const savedTabs = JSON.parse(sessionStorage.getItem("sipres_open_tabs") || "[]");

    savedTabs.forEach((tab) => {
        createTab(tab);
    });

    const activeTab = sessionStorage.getItem("sipres_active_tab");

    if (activeTab) {
        activateTab(activeTab);
    }
});