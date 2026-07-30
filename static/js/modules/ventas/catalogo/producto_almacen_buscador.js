document.addEventListener("DOMContentLoaded", function () {
    const widget = document.querySelector("[data-producto-almacen-buscador='true']");

    if (!widget) {
        return;
    }

    const searchUrl = widget.dataset.searchUrl;
    const searchInput = document.getElementById("productoAlmacenSearch");
    const resultsBox = document.getElementById("productoAlmacenResults");
    const selectedBox = document.getElementById("productoAlmacenSelected");
    const hiddenInput = document.getElementById("id_producto_almacen_relacionado");

    let clearButton = document.getElementById("productoAlmacenClear");
    let debounceTimer = null;

    function escapeHtml(value) {
        return String(value || "")
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;")
            .replaceAll("'", "&#039;");
    }

    function hideResults() {
        resultsBox.hidden = true;
        resultsBox.innerHTML = "";
    }

    function renderSelected(producto) {
        hiddenInput.value = producto.id;

        selectedBox.innerHTML = `
            <div class="ventas-almacen-selected-card is-selected">
                <div>
                    <span class="ventas-almacen-selected-label">
                        Producto relacionado
                    </span>
                    <strong>
                        ${escapeHtml(producto.codigo)} - ${escapeHtml(producto.nombre)}
                    </strong>
                    <p>
                        Stock disponible: ${escapeHtml(producto.stock)}
                        · Ubicación: ${escapeHtml(producto.ubicacion)}
                    </p>
                </div>

                <button type="button"
                        class="btn btn-sm btn-outline-danger"
                        id="productoAlmacenClear">
                    <i class="bi bi-x-lg"></i>
                </button>
            </div>
        `;

        clearButton = document.getElementById("productoAlmacenClear");
        bindClearButton();

        searchInput.value = "";
        hideResults();
    }

    function renderEmptySelected() {
        hiddenInput.value = "";

        selectedBox.innerHTML = `
            <div class="ventas-almacen-selected-card">
                <div>
                    <span class="ventas-almacen-selected-label">
                        Sin relación directa
                    </span>
                    <strong>No se ha seleccionado producto de almacén.</strong>
                    <p>
                        El sistema buscará por nombre parecido cuando se valide la requisición.
                    </p>
                </div>

                <button type="button"
                        class="btn btn-sm btn-outline-danger"
                        id="productoAlmacenClear"
                        hidden>
                    <i class="bi bi-x-lg"></i>
                </button>
            </div>
        `;

        clearButton = document.getElementById("productoAlmacenClear");
        bindClearButton();
    }

    function renderResults(productos) {
        if (!productos.length) {
            resultsBox.innerHTML = `
                <div class="ventas-almacen-no-results">
                    No se encontraron productos de almacén con esa búsqueda.
                </div>
            `;
            resultsBox.hidden = false;
            return;
        }

        resultsBox.innerHTML = productos.map(function (producto) {
            return `
                <button type="button"
                        class="ventas-almacen-result-item"
                        data-id="${escapeHtml(producto.id)}"
                        data-codigo="${escapeHtml(producto.codigo)}"
                        data-nombre="${escapeHtml(producto.nombre)}"
                        data-stock="${escapeHtml(producto.stock)}"
                        data-ubicacion="${escapeHtml(producto.ubicacion)}">
                    <div>
                        <strong>${escapeHtml(producto.codigo)} - ${escapeHtml(producto.nombre)}</strong>
                        <span>
                            ${escapeHtml(producto.marca)}
                            ${producto.modelo ? " · " + escapeHtml(producto.modelo) : ""}
                        </span>
                    </div>

                    <div class="ventas-almacen-result-meta">
                        <span>Stock: ${escapeHtml(producto.stock)}</span>
                        <span>${escapeHtml(producto.ubicacion)}</span>
                    </div>
                </button>
            `;
        }).join("");

        resultsBox.hidden = false;

        resultsBox.querySelectorAll(".ventas-almacen-result-item").forEach(function (button) {
            button.addEventListener("click", function () {
                renderSelected({
                    id: button.dataset.id,
                    codigo: button.dataset.codigo,
                    nombre: button.dataset.nombre,
                    stock: button.dataset.stock,
                    ubicacion: button.dataset.ubicacion,
                });
            });
        });
    }

    function searchProductos(query) {
        const url = `${searchUrl}?q=${encodeURIComponent(query)}`;

        fetch(url, {
            method: "GET",
            credentials: "same-origin",
            headers: {
                "X-Requested-With": "XMLHttpRequest",
            },
        })
            .then(function (response) {
                if (!response.ok) {
                    throw new Error("Error al buscar productos de almacén.");
                }

                return response.json();
            })
            .then(function (data) {
                renderResults(data.results || []);
            })
            .catch(function () {
                resultsBox.innerHTML = `
                    <div class="ventas-almacen-no-results">
                        No se pudo realizar la búsqueda. Intenta nuevamente.
                    </div>
                `;
                resultsBox.hidden = false;
            });
    }

    function bindClearButton() {
        if (!clearButton) {
            return;
        }

        clearButton.addEventListener("click", function () {
            renderEmptySelected();
            searchInput.focus();
        });
    }

    searchInput.addEventListener("input", function () {
        const query = searchInput.value.trim();

        clearTimeout(debounceTimer);

        if (query.length < 2) {
            hideResults();
            return;
        }

        debounceTimer = setTimeout(function () {
            searchProductos(query);
        }, 280);
    });

    document.addEventListener("click", function (event) {
        if (!widget.contains(event.target)) {
            hideResults();
        }
    });

    bindClearButton();
});