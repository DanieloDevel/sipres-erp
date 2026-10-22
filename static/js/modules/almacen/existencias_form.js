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

    if (productoWidget) {
        const searchInput = document.getElementById("productoAlmacenSearch");
        const searchButton = document.getElementById("productoAlmacenSearchButton");
        const clearButton = document.getElementById("productoAlmacenSearchClear");
        const searchStatus = document.getElementById("productoAlmacenSearchStatus");
        const resultsBox = document.getElementById("productoAlmacenResults");
        const selectedBox = document.getElementById("productoAlmacenSelected");
        let searching = false;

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
            if (productoWidget.dataset.selectUrlTemplate) {
                window.location.assign(
                    productoWidget.dataset.selectUrlTemplate.replace("producto=0", `producto=${encodeURIComponent(product.id)}`)
                );
                return;
            }
            if (!productoInput || !selectedBox) return;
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

        const runSearch = function () {
            if (searching) return;
            const query = searchInput.value.trim();
            if (query.length < 2) {
                hideResults();
                if (searchStatus) searchStatus.textContent = "Escribe al menos dos caracteres.";
                return;
            }
            searching = true;
            if (searchButton) searchButton.disabled = true;
            if (searchStatus) searchStatus.textContent = "Buscando productos…";
            fetch(`${productoWidget.dataset.searchUrl}?q=${encodeURIComponent(query)}`, {
                credentials: "same-origin",
                headers: {"X-Requested-With": "XMLHttpRequest"},
            })
                .then(function (response) {
                    if (!response.ok) throw new Error("No se pudo buscar el producto.");
                    return response.json();
                })
                .then(function (data) {
                    const products = data.results || [];
                    renderResults(products);
                    if (searchStatus) searchStatus.textContent = products.length ? `${products.length} resultado(s).` : "Sin resultados.";
                })
                .catch(function () {
                    resultsBox.innerHTML = '<div class="p-3 text-danger">No se pudo realizar la búsqueda.</div>';
                    resultsBox.hidden = false;
                    if (searchStatus) searchStatus.textContent = "Error al buscar.";
                })
                .finally(function () {
                    searching = false;
                    if (searchButton) searchButton.disabled = false;
                });
        };

        if (searchButton) searchButton.addEventListener("click", runSearch);
        searchInput.addEventListener("keydown", function (event) {
            if (event.key === "Enter") {
                event.preventDefault();
                runSearch();
            }
        });
        if (clearButton) clearButton.addEventListener("click", function () {
            searchInput.value = "";
            hideResults();
            if (searchStatus) searchStatus.textContent = "";
            searchInput.focus();
        });
        document.addEventListener("click", function (event) {
            if (!productoWidget.contains(event.target) && !productoWidget.dataset.selectUrlTemplate) hideResults();
        });
        if (productoInput && selectedBox) bindClear();
    }

});

// La selección visual de ubicaciones vive en selector_ubicacion_mapa.js.
