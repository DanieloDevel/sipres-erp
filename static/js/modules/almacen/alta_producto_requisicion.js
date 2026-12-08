document.addEventListener("DOMContentLoaded", function () {
    const form = document.getElementById("formAltaProductoRequisicion");
    if (!form) return;
    const modalElement = document.getElementById("modalAltaProductoRequisicion");
    const errorsBox = document.getElementById("altaProductoErrores");
    const messageBox = document.getElementById("altaProductoMensaje");
    const searchInput = document.getElementById("buscarProductoExistenteRequisicion");
    const searchButton = document.getElementById("buscarProductoExistenteBoton");
    const searchResults = document.getElementById("productosExistentesResultado");
    let validationId = "";

    // Delegación: también funciona con partidas actualizadas después de cerrar la revisión.
    document.addEventListener("click", function (event) {
        const button = event.target.closest(".js-alta-producto-requisicion");
        if (!button) return;
        form.action = button.dataset.url;
        validationId = button.dataset.validacionId;
        errorsBox.classList.add("d-none");
        messageBox.classList.add("d-none");
        const modalidad = form.querySelector("[name='modalidad_inventario']");
        if (modalidad) modalidad.value = "CONVENCIONAL";
        form.querySelector("[name='nombre']").value = button.dataset.nombre || "";
        form.querySelector("[name='descripcion']").value = button.dataset.descripcion || "";
    });

    function searchExisting() {
        const query = searchInput.value.trim();
        if (query.length < 2) {
            searchResults.textContent = "Escribe al menos dos caracteres.";
            return;
        }
        searchButton.disabled = true;
        fetch(`${searchButton.dataset.url}?q=${encodeURIComponent(query)}`, {
            credentials: "same-origin",
            headers: {"X-Requested-With": "XMLHttpRequest"},
        }).then(function (response) {
            if (!response.ok) throw new Error();
            return response.json();
        }).then(function (data) {
            const products = data.results || [];
            searchResults.replaceChildren();
            if (!products.length) {
                searchResults.textContent = "No se encontraron coincidencias activas.";
                return;
            }
            products.forEach(function (product) {
                const item = document.createElement("div");
                item.className = "border rounded p-2 mt-2";
                const title = document.createElement("strong");
                title.textContent = `${product.codigo} · ${product.nombre}`;
                const detail = document.createElement("div");
                detail.className = "text-muted";
                detail.textContent = `${product.marca || "Sin marca"}${product.modelo ? " · " + product.modelo : ""} · Stock ${product.stock} ${product.unidad_clave || ""}`;
                item.append(title, detail);
                searchResults.appendChild(item);
            });
        }).catch(function () {
            searchResults.textContent = "No se pudo consultar el catálogo.";
        }).finally(function () { searchButton.disabled = false; });
    }
    searchButton.addEventListener("click", searchExisting);
    searchInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter") { event.preventDefault(); searchExisting(); }
    });

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        const submit = form.querySelector("button[type='submit']");
        const loaderToken = window.SiPREsLoader?.show(
            "Creando y vinculando producto",
            "Asignando el código interno y actualizando la requisición."
        );
        submit.disabled = true;
        errorsBox.classList.add("d-none");
        fetch(form.action, {
            method: "POST",
            body: new FormData(form),
            credentials: "same-origin",
            headers: {"X-Requested-With": "XMLHttpRequest"},
        }).then(async function (response) {
            const data = await response.json();
            if (!response.ok) throw data;
            return data;
        }).then(function (data) {
            const container = document.querySelector(`[data-producto-contexto='${validationId}']`);
            if (container) container.innerHTML = data.html;
            messageBox.textContent = data.message;
            messageBox.className = "alert alert-success";
            window.setTimeout(function () {
                bootstrap.Modal.getOrCreateInstance(modalElement).hide();
            }, 500);
        }).catch(function (data) {
            const errors = data.errors || {};
            const lines = Object.entries(errors).flatMap(function ([field, messages]) {
                return messages.map(function (message) { return `${field}: ${message}`; });
            });
            errorsBox.textContent = lines.length ? lines.join(" · ") : (data.message || "No se pudo crear el producto.");
            errorsBox.classList.remove("d-none");
        }).finally(function () {
            window.SiPREsLoader?.hide(loaderToken);
            submit.disabled = false;
        });
    });
});
