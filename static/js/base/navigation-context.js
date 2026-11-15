(function (global) {
    "use strict";

    const VERSION = 2;
    const STORAGE_KEY = "sipres_workspace_state_v2";
    const SENSITIVE_QUERY_KEYS = /^(csrfmiddlewaretoken|csrf|token|access_token|refresh_token|password|passwd|secret|signature|api_key|apikey|key|next)$/i;
    const SENSITIVE_ACCOUNT_PATH = /^\/accounts\/.*(?:restablec|recuper|reset|token|activar)/i;
    const MODULE_ALIASES = Object.freeze({
        accounts: "accounts", almacen: "almacen", auditoria: "auditoria",
        catalogos: "catalogos", compras: "compras", direccion: "direccion",
        finanzas: "finanzas",
        "mi-espacio": "mi_espacio", mi_espacio: "mi_espacio",
        notificaciones: "notificaciones", proyectos: "proyectos",
        "recursos-humanos": "recursos_humanos", recursos_humanos: "recursos_humanos",
        reglamento: "reglamento", sistema: "sistema", ventas: "ventas",
    });

    function text(value, maximum) {
        return String(value || "").replace(/\s+/g, " ").trim().slice(0, maximum);
    }

    function normalizeTabId(value) {
        return text(value, 100).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "")
            .replaceAll("/", "-")
            .replaceAll(" ", "-").replace(/[^a-z0-9-_]/g, "").slice(0, 80);
    }

    function safeUrl(value, origin) {
        if (!value) return "";
        try {
            const base = origin || global.location?.origin || "http://localhost";
            const url = new URL(value, base);
            if (url.origin !== base || !["http:", "https:"].includes(url.protocol)) return "";
            if (SENSITIVE_ACCOUNT_PATH.test(url.pathname)) return "";
            Array.from(url.searchParams.keys()).forEach(function (key) {
                if (SENSITIVE_QUERY_KEYS.test(key)) url.searchParams.delete(key);
            });
            return `${url.pathname}${url.search}${url.hash}`;
        } catch (_) { return ""; }
    }

    function moduleFromPath(value, origin) {
        const safe = safeUrl(value, origin);
        if (!safe) return "";
        try {
            const base = origin || global.location?.origin || "http://localhost";
            const segment = new URL(safe, base).pathname.split("/").filter(Boolean)[0] || "";
            return MODULE_ALIASES[segment] || "";
        } catch (_) { return ""; }
    }

    function sectionFromPath(value, origin) {
        const safe = safeUrl(value, origin);
        if (!safe) return "";
        try {
            const base = origin || global.location?.origin || "http://localhost";
            const parts = new URL(safe, base).pathname.split("/").filter(Boolean);
            return text(parts[1] || "", 80).toLowerCase().replace(/[^a-z0-9_-]/g, "-");
        } catch (_) { return ""; }
    }

    function normalizeModule(value, fallbackUrl, origin) {
        const key = text(value, 50).toLowerCase().replace(/\s+/g, "-");
        return MODULE_ALIASES[key] || moduleFromPath(fallbackUrl, origin);
    }

    const SHARED_FOLLOW_PATH = "/ventas/seguimiento-servicios/";
    const SHARED_FOLLOW_LABELS = Object.freeze({
        direccion: "Dirección", ventas: "Ventas", proyectos: "Proyectos",
    });

    function sharedFollowContext(url, module, moduleUrl, tabId, origin) {
        const safe = safeUrl(url, origin);
        if (!safe || safe.split(/[?#]/)[0] !== SHARED_FOLLOW_PATH
                || !Object.prototype.hasOwnProperty.call(SHARED_FOLLOW_LABELS, module)) return null;
        return normalizeContext({
            module, section: "seguimiento-servicios", title: "Seguimiento de servicios",
            canonicalUrl: safe, tabId,
            breadcrumbs: [
                { label: SHARED_FOLLOW_LABELS[module], url: safeUrl(moduleUrl, origin) },
                { label: "Seguimiento de servicios", current: true },
            ],
        }, {}, origin);
    }

    function retainSharedFollowContext(incoming, previous, origin) {
        const fresh = normalizeContext(incoming, {}, origin);
        const prior = normalizeContext(previous, {}, origin);
        if (fresh.canonicalUrl.split(/[?#]/)[0] !== SHARED_FOLLOW_PATH
                || prior.canonicalUrl.split(/[?#]/)[0] !== SHARED_FOLLOW_PATH) return fresh;
        const first = prior.breadcrumbs[0];
        if (!first || first.label !== SHARED_FOLLOW_LABELS[prior.module]) return fresh;
        const selected = sharedFollowContext(
            fresh.canonicalUrl, prior.module, first.url, fresh.tabId, origin
        );
        return selected ? { ...fresh, module: selected.module,
            section: selected.section, breadcrumbs: selected.breadcrumbs } : fresh;
    }

    function normalizeBreadcrumbs(items, origin) {
        if (!Array.isArray(items)) return [];
        return items.slice(0, 8).map(function (item) {
            if (!item || typeof item !== "object") return null;
            const label = text(item.label, 120);
            if (!label) return null;
            return { label, url: item.current ? "" : safeUrl(item.url, origin), current: Boolean(item.current) };
        }).filter(Boolean);
    }

    function normalizeContext(input, fallback, origin) {
        const source = input && typeof input === "object" ? input : {};
        const defaults = fallback && typeof fallback === "object" ? fallback : {};
        const canonicalUrl = safeUrl(source.canonicalUrl || defaults.canonicalUrl || defaults.url, origin);
        return {
            module: normalizeModule(source.module || defaults.module, canonicalUrl, origin),
            section: text(source.section || defaults.section || sectionFromPath(canonicalUrl, origin), 80),
            title: text(source.title || defaults.title || "SiPREs", 160) || "SiPREs",
            canonicalUrl,
            tabId: normalizeTabId(source.tabId || defaults.tabId),
            breadcrumbs: normalizeBreadcrumbs(source.breadcrumbs || defaults.breadcrumbs, origin),
            navigationEpoch: Number.isFinite(Number(source.navigationEpoch)) ? Number(source.navigationEpoch) : 0,
        };
    }

    function isTrustedMessage(event, origin, knownSources) {
        return Boolean(
            event && event.origin === origin && Array.isArray(knownSources)
            && knownSources.includes(event.source)
        );
    }

    function parseState(raw, origin) {
        if (!raw) return null;
        try {
            const data = typeof raw === "string" ? JSON.parse(raw) : raw;
            if (!data || data.version !== VERSION || !Array.isArray(data.tabs)) return null;
            const seen = new Set();
            const tabs = data.tabs.slice(0, 50).map(function (tab) {
                if (!tab || typeof tab !== "object") return null;
                const id = normalizeTabId(tab.id);
                const url = safeUrl(tab.currentUrl || tab.url, origin);
                if (!id || !url || seen.has(id)) return null;
                seen.add(id);
                const context = normalizeContext(tab.context, { tabId: id, title: tab.title, canonicalUrl: url }, origin);
                return {
                    id, title: context.title, url: safeUrl(tab.url, origin) || url,
                    currentUrl: context.canonicalUrl || url,
                    icon: /^bi-[a-z0-9-]+$/i.test(tab.icon || "") ? tab.icon : "bi-circle",
                    context,
                };
            }).filter(Boolean);
            return {
                version: VERSION,
                activeTab: normalizeTabId(data.activeTab || "mi-espacio") || "mi-espacio",
                tabs,
            };
        } catch (_) { return null; }
    }

    global.SiPREsNavigationContext = Object.freeze({
        VERSION, STORAGE_KEY, normalizeTabId, safeUrl, moduleFromPath, sectionFromPath,
        normalizeBreadcrumbs, normalizeContext, parseState, isTrustedMessage,
        sharedFollowContext, retainSharedFollowContext,
    });
})(typeof window !== "undefined" ? window : globalThis);
