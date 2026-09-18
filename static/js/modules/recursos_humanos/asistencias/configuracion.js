document.addEventListener("DOMContentLoaded", () => {
    const searchInput = document.getElementById("asistenciaConfigSearch");
    const rows = document.querySelectorAll(".ui-table tbody tr[data-search]");

    if (!searchInput || !rows.length) return;

    function normalizeText(value) {
        return value
            .toLowerCase()
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .trim();
    }

    searchInput.addEventListener("input", () => {
        const query = normalizeText(searchInput.value);

        rows.forEach((row) => {
            const searchableText = normalizeText(row.dataset.search || "");
            row.style.display = searchableText.includes(query) ? "" : "none";
        });
    });
});