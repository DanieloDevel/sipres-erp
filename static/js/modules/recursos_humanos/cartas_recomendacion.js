document.addEventListener("DOMContentLoaded", function () {
    const searchInput = document.getElementById("cartasRecomendacionSearch");

    if (!searchInput) {
        return;
    }

    searchInput.addEventListener("input", function () {
        const query = this.value.trim().toLowerCase();
        const rows = document.querySelectorAll("tr[data-search]");

        rows.forEach(function (row) {
            const text = row.dataset.search.toLowerCase();

            if (text.includes(query)) {
                row.style.display = "";
            } else {
                row.style.display = "none";
            }
        });
    });
});