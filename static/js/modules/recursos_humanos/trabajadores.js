document.addEventListener("DOMContentLoaded", () => {
    const searchInput = document.getElementById("trabajadorSearch");
    const rows = document.querySelectorAll(".ui-table tbody tr[data-search]");

    if (searchInput && rows.length) {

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
    }

    const table = document.getElementById("trabajadoresTable");
    if (!table || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    const clear = () => table.querySelectorAll(".is-row-hover,.is-column-hover,.is-cell-hover").forEach((el) => el.classList.remove("is-row-hover", "is-column-hover", "is-cell-hover"));
    table.addEventListener("pointerover", (event) => {
        const cell = event.target.closest("th,td");
        if (!cell || !table.contains(cell)) return;
        clear();
        const row = cell.closest("tr");
        if (row && row.parentElement.tagName === "TBODY") row.querySelectorAll("td").forEach((item) => item.classList.add("is-row-hover"));
        table.querySelectorAll("tr").forEach((item) => { if (item.children[cell.cellIndex]) item.children[cell.cellIndex].classList.add("is-column-hover"); });
        cell.classList.add("is-cell-hover");
    });
    table.addEventListener("pointerleave", clear);
});
