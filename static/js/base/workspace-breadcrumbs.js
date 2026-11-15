(function (global) {
    "use strict";

    const Navigation = global.SiPREsNavigationContext;
    const MODULE_LABELS = Object.freeze({
        almacen: "Almacén", compras: "Compras", direccion: "Dirección",
        finanzas: "Finanzas", licitaciones: "Licitaciones", mesa_ayuda: "Mesa de Ayuda",
        mi_espacio: "Mi espacio", proyectos: "Proyectos", reglamento: "Reglamento",
        recursos_humanos: "Recursos Humanos", sistema: "Sistema", ventas: "Ventas",
    });

    function humanize(value) {
        return String(value || "").replace(/[-_]+/g, " ").replace(/\b\w/g, function (letter) {
            return letter.toUpperCase();
        }).trim().slice(0, 120);
    }

    function fallbackItems(context) {
        const items = [];
        const moduleLabel = MODULE_LABELS[context?.module] || humanize(context?.module);
        const sectionLabel = humanize(context?.section);
        const title = String(context?.title || "SiPREs").replace(/\s+/g, " ").trim().slice(0, 160);
        if (moduleLabel) items.push({ label: moduleLabel, url: "", current: false });
        if (sectionLabel && sectionLabel.toLowerCase() !== moduleLabel.toLowerCase()) {
            items.push({ label: sectionLabel, url: "", current: false });
        }
        if (!items.length || title.toLowerCase() !== items[items.length - 1].label.toLowerCase()) {
            items.push({ label: title, url: "", current: true });
        } else {
            items[items.length - 1].current = true;
        }
        return items;
    }

    function normalizeItems(context, origin) {
        const explicit = Navigation?.normalizeBreadcrumbs(context?.breadcrumbs, origin) || [];
        const items = explicit.length ? explicit : fallbackItems(context || {});
        return items.slice(0, 8).map(function (item, index) {
            const current = index === items.length - 1;
            return {
                label: String(item.label || "").replace(/\s+/g, " ").trim().slice(0, 120),
                url: current ? "" : (Navigation?.safeUrl(item.url, origin) || ""),
                current,
            };
        }).filter(function (item) { return Boolean(item.label); });
    }

    function render(container, context) {
        if (!container) return [];
        const list = container.querySelector(".workspace-breadcrumbs-list");
        if (!list) return [];
        const items = normalizeItems(context, global.location?.origin);
        list.replaceChildren();
        items.forEach(function (item) {
            const row = document.createElement("li");
            row.className = "workspace-breadcrumbs-item";
            if (item.current) {
                const current = document.createElement("span");
                current.className = "workspace-breadcrumbs-current";
                current.setAttribute("aria-current", "page");
                current.textContent = item.label;
                current.title = item.label;
                row.appendChild(current);
            } else if (item.url) {
                const link = document.createElement("a");
                link.href = item.url;
                link.dataset.workspaceBreadcrumbUrl = item.url;
                link.textContent = item.label;
                link.title = `Ir a ${item.label}`;
                row.appendChild(link);
            } else {
                const label = document.createElement("span");
                label.className = "workspace-breadcrumbs-label";
                label.textContent = item.label;
                label.title = item.label;
                row.appendChild(label);
            }
            list.appendChild(row);
        });
        container.hidden = items.length === 0;
        return items;
    }

    function activeFallback() {
        const tab = document.querySelector(".workspace-tab.active");
        if (!tab) return { module: "mi_espacio", title: "Mi espacio" };
        return {
            module: tab.dataset.module || (tab.dataset.tabId === "mi-espacio" ? "mi_espacio" : ""),
            section: tab.dataset.section || "",
            title: tab.dataset.title || tab.textContent || "SiPREs",
        };
    }

    global.SiPREsWorkspaceBreadcrumbs = Object.freeze({ humanize, fallbackItems, normalizeItems, render });

    if (typeof document === "undefined") return;
    document.addEventListener("DOMContentLoaded", function () {
        const container = document.getElementById("workspaceBreadcrumbs");
        if (!container) return;
        const refresh = function () {
            render(container, global.sipresGetActiveNavigationContext?.() || activeFallback());
        };
        container.addEventListener("click", function (event) {
            const link = event.target.closest("[data-workspace-breadcrumb-url]");
            if (!link) return;
            event.preventDefault();
            global.sipresNavigateActiveWorkspace?.(link.dataset.workspaceBreadcrumbUrl);
        });
        document.addEventListener("sipres:workspace-tab-activated", refresh);
        document.addEventListener("sipres:workspace-context-updated", function (event) {
            const active = document.querySelector(".workspace-tab.active")?.dataset.tabId;
            if (!event.detail?.tabId || event.detail.tabId === active) refresh();
        });
        refresh();
    });
})(typeof window !== "undefined" ? window : globalThis);
