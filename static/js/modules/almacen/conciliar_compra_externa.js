document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector("[data-compra-externa-form]");
    if (!form) return;
    const input = document.getElementById("buscarProductoCompra");
    const button = document.getElementById("ejecutarBusquedaProducto");
    const results = document.getElementById("resultadosProductoCompra");
    const productId = document.getElementById("id_producto_compra");
    const selected = document.getElementById("productoCompraSeleccionado");
    const selector = document.querySelector("[data-selector-ubicacion='true']");
    const escapeHtml = (value) => String(value || "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
    const search = function () {
        const query = input.value.trim();
        if (!query) { results.innerHTML = '<div class="small text-muted">Escribe un término y presiona Buscar.</div>'; return; }
        button.disabled = true;
        results.innerHTML = '<div class="small text-muted">Buscando…</div>';
        fetch(`${form.dataset.productosUrl}?q=${encodeURIComponent(query)}`, {credentials: "same-origin", headers: {"X-Requested-With": "XMLHttpRequest"}})
            .then((response) => { if (!response.ok) throw new Error(); return response.json(); })
            .then((data) => {
                results.innerHTML = (data.results || []).map((item) => `<button type="button" class="list-group-item list-group-item-action" data-producto='${escapeHtml(JSON.stringify(item))}'><strong>${escapeHtml(item.nombre)}</strong><br><small>${escapeHtml(item.codigo)} · ${escapeHtml(item.marca)} ${escapeHtml(item.modelo)} · ${escapeHtml(item.unidad_clave || item.unidad)}</small></button>`).join("") || '<div class="small text-muted">Sin coincidencias. Puedes dar de alta el producto.</div>';
            }).catch(() => { results.innerHTML = '<div class="small text-danger">No fue posible consultar el catálogo.</div>'; })
            .finally(() => { button.disabled = false; });
    };
    button.addEventListener("click", search);
    input.addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); search(); } });
    results.addEventListener("click", function (event) {
        const option = event.target.closest("[data-producto]");
        if (!option) return;
        const item = JSON.parse(option.dataset.producto);
        productId.value = item.id;
        selected.innerHTML = `<strong>${escapeHtml(item.nombre)}</strong> · ${escapeHtml(item.unidad_clave || item.unidad)}`;
        results.innerHTML = "";
        if (item.almacen_predeterminado_id && item.ubicacion_predeterminada_id) {
            selector.dispatchEvent(new CustomEvent("almacen:seleccionar-ubicacion", {detail: {almacenId: item.almacen_predeterminado_id, ubicacionId: item.ubicacion_predeterminada_id}}));
        }
    });
    const storageKey = `sipres-compra-externa-${form.dataset.compraId}`;
    try {
        const saved = JSON.parse(sessionStorage.getItem(storageKey) || "null");
        if (saved) ["cantidad_utilizada", "cantidad_sobrante", "cantidad_merma", "observaciones"].forEach((name) => { if (form.elements[name] && saved[name] != null) form.elements[name].value = saved[name]; });
    } catch (_) {}
    document.querySelector("[data-alta-producto]")?.addEventListener("click", function () {
        const values = {}; ["cantidad_utilizada", "cantidad_sobrante", "cantidad_merma", "observaciones"].forEach((name) => { values[name] = form.elements[name]?.value || ""; }); sessionStorage.setItem(storageKey, JSON.stringify(values));
    });
    form.addEventListener("submit", function () { sessionStorage.removeItem(storageKey); });
});
