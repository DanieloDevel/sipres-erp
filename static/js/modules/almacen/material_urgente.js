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
    container.addEventListener("click", function (event) {
        const button = event.target.closest("[data-quitar-partida]");
        if (!button || container.querySelectorAll("[data-partida-urgente]").length <= 1) return;
        button.closest("[data-partida-urgente]")?.remove();
        updateRemoveButtons();
    });
    updateRemoveButtons();
});
