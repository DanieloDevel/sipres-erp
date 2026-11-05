"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
require("../static/js/base/navigation-context.js");
require("../static/js/base/workspace-breadcrumbs.js");

const Breadcrumbs = globalThis.SiPREsWorkspaceBreadcrumbs;
const origin = "http://127.0.0.1:8121";
let checks = 0;
function check(fn) { fn(); checks += 1; }

check(() => assert.equal(Breadcrumbs.humanize("recursos_humanos"), "Recursos Humanos"));
check(() => assert.deepEqual(
    Breadcrumbs.normalizeItems({ module: "compras", section: "ordenes", title: "OC-123" }, origin),
    [
        { label: "Compras", url: "", current: false },
        { label: "Ordenes", url: "", current: false },
        { label: "OC-123", url: "", current: true },
    ],
));
check(() => assert.equal(
    Breadcrumbs.normalizeItems({ breadcrumbs: [
        { label: "Compras", url: "/compras/?embed=1" },
        { label: "OC-123", current: true },
    ] }, origin)[0].url,
    "/compras/?embed=1",
));
check(() => assert.equal(
    Breadcrumbs.normalizeItems({ breadcrumbs: [
        { label: "Malicioso", url: "javascript:alert(1)" },
        { label: "Detalle", current: true },
    ] }, origin)[0].url,
    "",
));
check(() => assert.equal(
    Breadcrumbs.normalizeItems({ breadcrumbs: [
        { label: "<img src=x onerror=alert(1)>", current: true },
    ] }, origin)[0].label,
    "<img src=x onerror=alert(1)>",
));
check(() => assert.equal(
    Breadcrumbs.normalizeItems({ breadcrumbs: [
        { label: "Externo", url: "https://example.invalid/" },
        { label: "Detalle", current: true },
    ] }, origin)[0].url,
    "",
));
check(() => assert.equal(
    Breadcrumbs.normalizeItems({ breadcrumbs: [
        { label: "A".repeat(200), url: "/ventas/" }, { label: "B", current: true },
    ] }, origin)[0].label.length,
    120,
));
check(() => assert.equal(
    Breadcrumbs.normalizeItems({ breadcrumbs: [
        { label: "Ventas", url: "/ventas/" }, { label: "Folio", url: "/ventas/expedientes/1/" },
    ] }, origin)[1].url,
    "",
));

const source = fs.readFileSync(require.resolve("../static/js/base/workspace-breadcrumbs.js"), "utf8");
const css = fs.readFileSync(require.resolve("../static/css/base/workspace-breadcrumbs.css"), "utf8");
check(() => assert.equal(source.includes("innerHTML"), false));
check(() => assert.equal(source.includes("textContent = item.label"), true));
check(() => assert.equal(css.includes('html[data-theme="dark"]'), true));
check(() => assert.equal(css.includes("@media (max-width: 768px)"), true));

console.log(`workspace-breadcrumbs: ${checks} comprobaciones correctas`);
