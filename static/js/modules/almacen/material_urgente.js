document.addEventListener("DOMContentLoaded", function () {
    const container = document.getElementById("partidasUrgentes");
    const template = document.getElementById("templatePartidaUrgente");
    const addButton = document.getElementById("agregarPartidaUrgente");
    if (!container || !template) return;
    const updateRemoveButtons = function () {
        const rows = container.querySelectorAll("[data-partida-urgente]");
        rows.forEach(function (row) {
            const button = row.querySelector("[data-quitar-partida]");
            if (button) button.disabled = rows.length <= 1;
        });
    };
    addButton?.addEventListener("click", function () {
        container.appendChild(template.content.cloneNode(true));
        updateRemoveButtons();
    });
    const normalizar = valor => String(valor || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
    container.addEventListener("input", function (event) {
        if (!event.target.matches("[data-buscar-material]")) return;
        const select = event.target.closest("[data-partida-urgente]").querySelector("select[name=producto_id]");
        const tokens = normalizar(event.target.value).split(/\s+/).filter(Boolean);
        for (const option of select.options) {
            const mostrar = !option.value || option.selected || tokens.every(t => normalizar(option.dataset.busqueda).includes(t));
            option.hidden = !mostrar;
            option.disabled = !mostrar;
        }
    });
    container.addEventListener("click", function (event) {
        const button = event.target.closest("[data-quitar-partida]");
        if (!button || container.querySelectorAll("[data-partida-urgente]").length <= 1) return;
        button.closest("[data-partida-urgente]")?.remove();
        updateRemoveButtons();
    });
    updateRemoveButtons();
});
