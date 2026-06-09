document.addEventListener("DOMContentLoaded", () => {
    const searchInput = document.getElementById("trabajadorSearch");
    const rows = document.querySelectorAll(".rh-table tbody tr[data-search]");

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
            const matches = searchableText.includes(query);

            row.style.display = matches ? "" : "none";
        });
    });
});