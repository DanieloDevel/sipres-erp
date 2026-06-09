document.addEventListener("DOMContentLoaded", () => {
    const rows = document.querySelectorAll(".horario-dia-row");

    function updateRow(row) {
        const check = row.querySelector(".horario-labora-check");
        const inputs = row.querySelectorAll(".horario-time-input");

        if (!check) return;

        inputs.forEach((input) => {
            input.disabled = !check.checked;

            if (!check.checked) {
                input.value = "";
            }
        });
    }

    rows.forEach((row) => {
        const check = row.querySelector(".horario-labora-check");

        updateRow(row);

        check?.addEventListener("change", () => {
            updateRow(row);
        });
    });
});