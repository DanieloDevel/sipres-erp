"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const {
    normalizeText,
    matchesQuery,
} = require("../static/js/base/table-live-search.js");

test("normaliza mayúsculas, acentos y espacios", () => {
    assert.equal(normalizeText("  José   Pérez ÁREA  "), "jose perez area");
});

test("encuentra múltiples términos sin distinguir acentos o mayúsculas", () => {
    assert.equal(
        matchesQuery("José Pérez · Administración · Activo", "ACTIVO jose administracion"),
        true
    );
});

test("requiere que todos los términos estén presentes aunque estén en distinto orden", () => {
    const indexedRow = "María López 2281234567 Ventas Ejecutiva 2 años Activo Completo Liberada";

    assert.equal(matchesQuery(indexedRow, "completo maria ventas"), true);
    assert.equal(matchesQuery(indexedRow, "ventas suspendido"), false);
});

test("rechaza la consulta cuando uno de varios términos no existe", () => {
    assert.equal(
        matchesQuery("ABC123 Compras Pendiente", "abc123 compras autorizado"),
        false
    );
});

test("conserva coincidencias parciales mientras el usuario escribe", () => {
    assert.equal(matchesQuery("Trabajador Recursos Humanos", "traba recur"), true);
});

test("una consulta vacía conserva todos los registros", () => {
    assert.equal(matchesQuery("Cualquier registro", ""), true);
});
