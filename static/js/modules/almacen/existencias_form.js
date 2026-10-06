document.addEventListener("DOMContentLoaded", function () {
    const productoWidget = document.querySelector("[data-producto-buscador='true']");
    const productoInput = document.getElementById("id_producto");

    function escapeHtml(value) {
        return String(value || "")
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;")
            .replaceAll("'", "&#039;");
    }

    if (productoWidget && productoInput) {
        const searchInput = document.getElementById("productoAlmacenSearch");
        const resultsBox = document.getElementById("productoAlmacenResults");
        const selectedBox = document.getElementById("productoAlmacenSelected");
        let debounceTimer = null;

        const hideResults = function () {
            resultsBox.hidden = true;
            resultsBox.innerHTML = "";
        };

        const bindClear = function () {
            const clear = document.getElementById("productoAlmacenClear");
            if (!clear) return;
            clear.addEventListener("click", function () {
                productoInput.value = "";
                selectedBox.innerHTML = '<div class="almacen-producto-seleccionado-card"><div><small>Producto seleccionado</small><strong>Selecciona un producto del catálogo.</strong></div></div>';
                searchInput.focus();
            });
        };

        const selectProduct = function (product) {
            productoInput.value = product.id;
            selectedBox.innerHTML = `
                <div class="almacen-producto-seleccionado-card is-selected">
                    <div>
                        <small>Producto seleccionado</small>
                        <strong>${escapeHtml(product.code)} · ${escapeHtml(product.name)}</strong>
                        <span>${escapeHtml(product.brand || "Sin marca")}${product.model ? " · " + escapeHtml(product.model) : ""}</span>
                    </div>
                    <button type="button" class="btn btn-sm btn-outline-danger" id="productoAlmacenClear" aria-label="Cambiar producto"><i class="bi bi-x-lg"></i></button>
                </div>`;
            searchInput.value = "";
            hideResults();
            bindClear();
        };

        const renderResults = function (products) {
            if (!products.length) {
                resultsBox.innerHTML = '<div class="p-3 text-muted">No se encontraron productos.</div>';
            } else {
                resultsBox.innerHTML = products.map(function (product) {
                    return `<button type="button" class="almacen-producto-resultado"
                        data-id="${escapeHtml(product.id)}" data-code="${escapeHtml(product.codigo)}"
                        data-name="${escapeHtml(product.nombre)}" data-brand="${escapeHtml(product.marca)}"
                        data-model="${escapeHtml(product.modelo)}">
                        <div><strong>${escapeHtml(product.codigo)} · ${escapeHtml(product.nombre)}</strong><span>${escapeHtml(product.marca)}${product.modelo ? " · " + escapeHtml(product.modelo) : ""}</span></div>
                        <span>Stock: ${escapeHtml(product.stock)} ${escapeHtml(product.unidad)}</span>
                    </button>`;
                }).join("");
            }
            resultsBox.hidden = false;
            resultsBox.querySelectorAll(".almacen-producto-resultado").forEach(function (button) {
                button.addEventListener("click", function () {
                    selectProduct({
                        id: button.dataset.id,
                        code: button.dataset.code,
                        name: button.dataset.name,
                        brand: button.dataset.brand,
                        model: button.dataset.model,
                    });
                });
            });
        };

        searchInput.addEventListener("input", function () {
            const query = searchInput.value.trim();
            clearTimeout(debounceTimer);
            if (query.length < 2) {
                hideResults();
                return;
            }
            debounceTimer = setTimeout(function () {
                fetch(`${productoWidget.dataset.searchUrl}?q=${encodeURIComponent(query)}`, {
                    credentials: "same-origin",
                    headers: {"X-Requested-With": "XMLHttpRequest"},
                })
                    .then(function (response) {
                        if (!response.ok) throw new Error("No se pudo buscar el producto.");
                        return response.json();
                    })
                    .then(function (data) { renderResults(data.results || []); })
                    .catch(function () {
                        resultsBox.innerHTML = '<div class="p-3 text-danger">No se pudo realizar la búsqueda.</div>';
                        resultsBox.hidden = false;
                    });
            }, 280);
        });
        document.addEventListener("click", function (event) {
            if (!productoWidget.contains(event.target)) hideResults();
        });
        bindClear();
    }

    const selector = document.querySelector("[data-selector-ubicacion='true']");
    if (!selector) return;

    const almacenSelect = document.getElementById("id_almacen");
    const ubicacionInput = document.getElementById("id_ubicacion");
    const ubicacionResumen = document.getElementById("ubicacionSeleccionada");
    const fallback = document.getElementById("ubicacionFallback");
    const mapButton = document.getElementById("abrirSelectorMapa");
    const modal = document.getElementById("mapaRackModal");
    const selectorPanel = document.getElementById("mapaRackSelector");
    const zoneLabel = document.getElementById("mapaRackZonaSeleccionada");
    const spacesBox = document.getElementById("mapaRackEspacios");
    const initialLocation = selector.dataset.ubicacionInicial;
    let locations = [];

    const selectLocation = function (location) {
        ubicacionInput.value = location.id;
        ubicacionResumen.classList.add("is-selected");
        ubicacionResumen.innerHTML = `<i class="bi bi-geo-alt-fill"></i><span>${escapeHtml(location.etiqueta)}</span>`;
        fallback.value = location.tiene_mapa ? "" : String(location.id);
        mapButton.dataset.mapa = location.mapa || "";
        mapButton.dataset.zona = location.zona || "";
        mapButton.dataset.almacen = location.etiqueta.split(" · ").slice(0, 2).join(" · ");
        mapButton.dataset.ubicacion = location.etiqueta;
    };

    const clearLocation = function () {
        ubicacionInput.value = "";
        ubicacionResumen.classList.remove("is-selected");
        ubicacionResumen.innerHTML = '<i class="bi bi-geo-alt"></i><span>Selecciona una ubicación.</span>';
        fallback.value = "";
    };

    const renderFallback = function () {
        const unmapped = locations.filter(function (location) { return !location.tiene_mapa; });
        fallback.innerHTML = '<option value="">Selecciona una ubicación alternativa</option>' + unmapped.map(function (location) {
            return `<option value="${escapeHtml(location.id)}">${escapeHtml(location.etiqueta)}</option>`;
        }).join("");
        fallback.disabled = !unmapped.length;
    };

    const loadLocations = function (preserveInitial) {
        const warehouseId = almacenSelect.value;
        locations = [];
        fallback.innerHTML = '<option value="">Cargando ubicaciones…</option>';
        fallback.disabled = true;
        mapButton.disabled = true;
        selectorPanel.hidden = true;
        if (!preserveInitial) clearLocation();
        if (!warehouseId) return;

        const url = selector.dataset.urlTemplate.replace("/0/", `/${warehouseId}/`);
        fetch(url, {credentials: "same-origin", headers: {"X-Requested-With": "XMLHttpRequest"}})
            .then(function (response) {
                if (!response.ok) throw new Error("No se pudieron cargar las ubicaciones.");
                return response.json();
            })
            .then(function (data) {
                locations = data.ubicaciones || [];
                const mapped = locations.filter(function (location) { return location.tiene_mapa; });
                mapButton.disabled = !mapped.length;
                if (mapped.length) {
                    mapButton.dataset.mapa = mapped[0].mapa;
                    mapButton.dataset.zona = "";
                    mapButton.dataset.almacen = data.almacen.etiqueta;
                }
                renderFallback();
                if (preserveInitial && initialLocation) {
                    const current = locations.find(function (location) { return String(location.id) === String(initialLocation); });
                    if (current) selectLocation(current);
                }
            })
            .catch(function () {
                fallback.innerHTML = '<option value="">No se pudieron cargar las ubicaciones</option>';
            });
    };

    almacenSelect.addEventListener("change", function () { loadLocations(false); });
    fallback.addEventListener("change", function () {
        const location = locations.find(function (item) { return String(item.id) === fallback.value; });
        if (location) selectLocation(location);
        else clearLocation();
    });

    modal.querySelectorAll(".mapa-zona").forEach(function (zone) {
        zone.addEventListener("click", function () {
            const mapCanvas = zone.closest("[data-mapa-lienzo]");
            if (!mapCanvas || mapCanvas.hidden) return;
            const zoneKey = zone.dataset.zona;
            const zoneLocations = locations
                .filter(function (location) { return location.mapa === mapCanvas.dataset.mapaLienzo && location.zona === zoneKey; })
                .sort(function (a, b) {
                    return (a.espacio || 0) - (b.espacio || 0) || a.nombre.localeCompare(b.nombre, "es");
                });
            modal.querySelectorAll(".mapa-zona").forEach(function (item) { item.classList.toggle("is-active", item === zone); });
            zoneLabel.textContent = zoneLocations[0]?.rack || zone.textContent.trim() || zoneKey;
            selectorPanel.hidden = false;
            spacesBox.classList.toggle("is-zigzag", mapCanvas.dataset.mapaLienzo === "PRINCIPAL" && zoneKey === "RACK-R");
            spacesBox.innerHTML = zoneLocations.length ? zoneLocations.map(function (location) {
                const label = location.espacio ? `Espacio ${location.espacio}` : location.nombre;
                return `<button type="button" class="mapa-rack-espacio" data-location-id="${location.id}">${escapeHtml(label)}</button>`;
            }).join("") : '<span class="text-muted">No hay espacios activos registrados en esta zona.</span>';
        });
    });

    spacesBox.addEventListener("click", function (event) {
        const button = event.target.closest("[data-location-id]");
        if (!button) return;
        const location = locations.find(function (item) { return String(item.id) === button.dataset.locationId; });
        if (!location) return;
        selectLocation(location);
        modal.classList.remove("is-open");
        modal.setAttribute("aria-hidden", "true");
        document.body.classList.remove("mapa-rack-bloqueado");
        mapButton.focus();
    });

    if (almacenSelect.value) loadLocations(true);
});
