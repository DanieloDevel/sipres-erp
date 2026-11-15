"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const read = (relative) => fs.readFileSync(path.join(root, relative), "utf8");
let checks = 0;
const verify = (condition, message) => {
    assert.ok(condition, message);
    checks += 1;
};

const base = read("templates/base/base.html");
const embed = read("templates/base/base_embed.html");
const topbar = read("templates/layouts/topbar.html");
const sidebar = read("templates/layouts/sidebar.html");
const variables = read("static/css/base/variables.css");
const workspace = read("static/css/base/workspace.css");
const topbarCss = read("static/css/base/topbar.css");
const notifications = read("static/js/layout/topbar_notifications.js");
const messages = read("static/js/base/global_messages.js");
const theme = read("static/js/base/theme-sync.js");

verify((topbar.match(/id="workspaceTabs"/g) || []).length === 1,
    "WorkTabs debe existir una sola vez en el topbar");
verify(!topbar.includes("Sistema de Planeación de Recursos Empresariales"),
    "El topbar no debe conservar el título institucional largo");
verify(sidebar.includes('<span class="sidebar-title">SiPREs</span>'),
    "El branding compacto debe mostrar SiPREs bajo el logo");
verify(base.indexOf("workspaceBreadcrumbs") < base.indexOf("workspaceBody"),
    "Las breadcrumbs deben preceder al contenido del workspace");
verify((base.match(/id="workspaceTabs"/g) || []).length === 0,
    "El layout no debe duplicar el contenedor de pestañas");
verify(base.includes("theme-sync.js") && embed.includes("theme-sync.js"),
    "El tema debe sincronizarse en layouts principal y embebido");
verify(theme.includes('event.source !== global.parent'),
    "El iframe debe rechazar mensajes de tema de fuentes desconocidas");
verify(theme.includes('event.origin !== global.location.origin'),
    "Los mensajes de tema deben validar el mismo origen");
verify(workspace.includes(".topbar-workspace .workspace-tabs"),
    "WorkTabs debe tener reglas específicas para el topbar");
verify(variables.includes("--sipres-z-modal") && variables.includes("--sipres-z-loader"),
    "La escala institucional debe incluir modal y loader");
verify(!read("static/css/base/loader.css").includes("backdrop-filter"),
    "El loader global no debe usar blur decorativo");
verify(topbarCss.includes("prefers-reduced-motion"),
    "La animación de la campana debe respetar movimiento reducido");
verify(notifications.includes("animarCampanaNueva"),
    "La campana debe animarse solo ante una notificación nueva");
verify(notifications.includes('btn.setAttribute("aria-expanded"'),
    "La campana debe exponer el estado del panel");
verify(messages.includes("SiPREsModal.informar"),
    "Errores y advertencias deben reutilizar el modal institucional");
verify(messages.includes("sourceIsWorkspace"),
    "Los mensajes del iframe deben validar su fuente registrada");
verify(topbar.includes('role="tablist"') && topbar.includes('role="tab"'),
    "WorkTabs debe conservar semántica de pestañas");
verify(read("static/js/base/workspace-tabs.js").includes('event.key === "ArrowRight"'),
    "WorkTabs debe admitir navegación por teclado");

console.log(`ui-shell: ${checks} comprobaciones correctas`);
