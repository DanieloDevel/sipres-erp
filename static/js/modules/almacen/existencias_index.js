document.addEventListener("DOMContentLoaded", function () {
    const page = document.querySelector("[data-existencias-index]");
    if (!page) return;

    const form = document.getElementById("existenciasFiltros");
    const textInput = document.getElementById("existenciasTexto");
    const warehouse = document.getElementById("existenciasAlmacen");
    const location = document.getElementById("existenciasUbicacion");
    const state = document.getElementById("existenciasEstado");
    const visibility = document.getElementById("existenciasVisibilidad");
    const clear = document.getElementById("existenciasLimpiar");
    const status = document.getElementById("existenciasEstadoBusqueda");
    const visibleCounter = document.getElementById("existenciasVisibles");
    const empty = document.getElementById("existenciasSinResultados");
    const rows = Array.from(document.querySelectorAll("[data-existencia-row]"));
    let appliedText = "";

    const normalize = function (value) {
        return String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
    };

    const filter = function () {
        let visible = 0;
        rows.forEach(function (row) {
            const matches = (!appliedText || normalize(row.dataset.search).includes(appliedText))
                && (!warehouse.value || row.dataset.almacen === warehouse.value)
                && (!location.value || row.dataset.ubicacion === location.value)
                && (!state.value || row.dataset.estado === state.value)
                && (visibility.value === "TODAS"
                    || (visibility.value === "OCULTAS" && row.dataset.oculta === "1")
                    || (visibility.value === "HABITUAL" && row.dataset.oculta !== "1"));
            row.hidden = !matches;
            if (matches) visible += 1;
        });
        visibleCounter.textContent = String(visible);
        empty.hidden = visible !== 0;
        status.textContent = visible ? `${visible} posición(es) encontradas.` : "Sin resultados para los filtros aplicados.";
    };

    const syncLocations = function () {
        Array.from(location.options).forEach(function (option) {
            if (!option.value) return;
            option.hidden = Boolean(warehouse.value && option.dataset.almacen !== warehouse.value);
        });
        if (location.selectedOptions[0]?.hidden) location.value = "";
    };

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        appliedText = normalize(textInput.value);
        filter();
    });
    warehouse.addEventListener("change", function () { syncLocations(); filter(); });
    location.addEventListener("change", filter);
    state.addEventListener("change", filter);
    visibility.addEventListener("change", filter);
    clear.addEventListener("click", function () {
        textInput.value = "";
        appliedText = "";
        warehouse.value = "";
        location.value = "";
        state.value = "";
        visibility.value = "HABITUAL";
        syncLocations();
        filter();
        textInput.focus();
    });
    filter();
});
