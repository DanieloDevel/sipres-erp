"use strict";

const assert = require("node:assert/strict");
require("../static/js/base/navigation-context.js");

const Navigation = globalThis.SiPREsNavigationContext;
const origin = "http://127.0.0.1:8121";
let checks = 0;
function check(fn) { fn(); checks += 1; }

check(() => assert.equal(Navigation.VERSION, 2));
check(() => assert.equal(Navigation.normalizeTabId("Compras / Órdenes"), "compras---ordenes"));
check(() => assert.equal(Navigation.safeUrl("/compras/ordenes/7/?embed=1", origin), "/compras/ordenes/7/?embed=1"));
check(() => assert.equal(Navigation.safeUrl("javascript:alert(1)", origin), ""));
check(() => assert.equal(Navigation.safeUrl("https://example.invalid/a", origin), ""));
check(() => assert.equal(Navigation.safeUrl("/accounts/restablecer/uid/token-secreto/", origin), ""));
check(() => assert.equal(
    Navigation.safeUrl("/ventas/expedientes/1/?embed=1&token=secreto&q=folio", origin),
    "/ventas/expedientes/1/?embed=1&q=folio"
));
check(() => assert.equal(Navigation.moduleFromPath("/ventas/expedientes/1/", origin), "ventas"));
check(() => assert.equal(Navigation.moduleFromPath("/recursos-humanos/trabajadores/", origin), "recursos_humanos"));
check(() => assert.equal(Navigation.sectionFromPath("/almacen/paqueteria/3/", origin), "paqueteria"));
check(() => assert.equal(Navigation.sectionFromPath("/ventas/?embed=1", origin), ""));

const seguimiento = "/ventas/seguimiento-servicios/?embed=1";
const navDireccion = Navigation.sharedFollowContext(
    seguimiento, "direccion", "/direccion/dashboard/?embed=1", "seguimiento-servicios", origin
);
check(() => assert.equal(navDireccion.module, "direccion"));
check(() => assert.deepEqual(navDireccion.breadcrumbs.map(x => x.label), [
    "Dirección", "Seguimiento de servicios",
]));
check(() => assert.equal(navDireccion.breadcrumbs[0].url, "/direccion/dashboard/?embed=1"));
check(() => assert.equal(Navigation.sharedFollowContext(seguimiento, "rrhh", "/rrhh/", "x", origin), null));
check(() => assert.equal(Navigation.sharedFollowContext(
    "/ventas/expedientes/", "direccion", "/direccion/", "x", origin
), null));
const navVent = Navigation.sharedFollowContext(seguimiento, "ventas", "/ventas/?embed=1", "seguimiento-servicios", origin);
check(() => assert.equal(navVent.module, "ventas"));
const navProy = Navigation.sharedFollowContext(seguimiento, "proyectos", "/proyectos/?embed=1", "seguimiento-servicios", origin);
check(() => assert.equal(navProy.module, "proyectos"));
check(() => assert.equal(Navigation.retainSharedFollowContext({
    canonicalUrl: seguimiento, module: "ventas", tabId: "seguimiento-servicios", title: "Seguimiento de servicios",
}, navDireccion, origin).module, "direccion"));
check(() => assert.equal(Navigation.retainSharedFollowContext({
    canonicalUrl: "/ventas/expedientes/10/?embed=1", module: "ventas", title: "Expediente",
}, navDireccion, origin).module, "ventas"));
check(() => assert.equal(Navigation.parseState(JSON.stringify({
    version: 2, activeTab: "seguimiento-servicios", tabs: [{
        id: "seguimiento-servicios", title: "Seguimiento de servicios", url: seguimiento,
        currentUrl: seguimiento, icon: "bi-signpost-split", context: navDireccion,
    }],
}), origin).tabs[0].context.module, "direccion"));

const context = Navigation.normalizeContext({
    title: "  OC-123  ", canonicalUrl: "/compras/ordenes/3/?embed=1",
    breadcrumbs: [{ label: "Compras", url: "/compras/" }, { label: "OC-123", current: true }],
    navigationEpoch: 10,
}, { tabId: "compras-ordenes" }, origin);
check(() => assert.equal(context.module, "compras"));
check(() => assert.equal(context.section, "ordenes"));
check(() => assert.equal(context.title, "OC-123"));
check(() => assert.equal(context.tabId, "compras-ordenes"));
check(() => assert.deepEqual(context.breadcrumbs[1], { label: "OC-123", url: "", current: true }));

const tenTabs = Array.from({ length: 10 }, (_, index) => ({
    id: `tab-${index}`, title: `Tab ${index}`, url: `/compras/solicitudes/${index}/?embed=1`,
    currentUrl: `/compras/solicitudes/${index}/detalle/?embed=1`, icon: "bi-cart",
}));
const state = Navigation.parseState(JSON.stringify({ version: 2, activeTab: "tab-9", tabs: tenTabs }), origin);
check(() => assert.equal(state.tabs.length, 10));
check(() => assert.equal(state.activeTab, "tab-9"));
check(() => assert.equal(state.tabs[4].currentUrl, "/compras/solicitudes/4/detalle/?embed=1"));
check(() => assert.equal(state.tabs[4].context.module, "compras"));
check(() => assert.equal(Navigation.parseState('{"version":1,"tabs":[]}', origin), null));
check(() => assert.equal(Navigation.parseState("not-json", origin), null));

const knownSource = {};
check(() => assert.equal(Navigation.isTrustedMessage({ origin, source: knownSource }, origin, [knownSource]), true));
check(() => assert.equal(Navigation.isTrustedMessage({ origin: "https://evil.invalid", source: knownSource }, origin, [knownSource]), false));
check(() => assert.equal(Navigation.isTrustedMessage({ origin, source: {} }, origin, [knownSource]), false));

console.log(`navigation-context: ${checks} comprobaciones correctas`);
