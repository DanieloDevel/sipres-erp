document.addEventListener("DOMContentLoaded", () => {
    const searchInput = document.getElementById("empresaTrabajadoresSearch");
    const rows = document.querySelectorAll("#empresaTrabajadoresTable tbody tr[data-search]");

    function normalizeText(value) {
        return value
            .toLowerCase()
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .trim();
    }

    if (searchInput && rows.length) {
        searchInput.addEventListener("input", () => {
            const query = normalizeText(searchInput.value);

            rows.forEach((row) => {
                const searchableText = normalizeText(row.dataset.search || "");
                row.style.display = searchableText.includes(query) ? "" : "none";
            });
        });
    }

    const toggleForms = document.querySelectorAll("[data-confirm-toggle='true']");

    toggleForms.forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (form.dataset.sipresConfirmado === "true") return;
            const message = form.dataset.confirmMessage || "¿Deseas continuar?";
            event.preventDefault();
            window.SiPREsModal.confirmar({
                titulo: "Confirmar cambio",
                mensaje: message,
                variante: "warning",
                onConfirmar: function () {
                    form.dataset.sipresConfirmado = "true";
                    form.requestSubmit(event.submitter || undefined);
                },
            });
        });
    });
});
