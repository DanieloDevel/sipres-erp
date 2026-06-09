document.addEventListener("DOMContentLoaded", () => {
    const sexoSelect = document.getElementById("id_sexo");
    const cartillaSection = document.getElementById("cartillaSection");
    const estadoCartilla = document.getElementById("id_estado_cartilla_militar");
    const numeroCartilla = document.getElementById("id_numero_cartilla_militar");

    const tieneInfonavit = document.getElementById("id_tiene_credito_infonavit");
    const infonavitFields = document.querySelectorAll(".infonavit-field");
    const numeroInfonavit = document.getElementById("id_numero_credito_infonavit");
    const descuentoInfonavit = document.getElementById("id_descuento_infonavit");

    function toggleCartillaMilitar() {
        if (!sexoSelect || !cartillaSection) return;

        const isMasculino = sexoSelect.value === "MASCULINO";

        cartillaSection.classList.toggle("rh-hidden", !isMasculino);

        if (!isMasculino) {
            if (estadoCartilla) estadoCartilla.value = "NO_APLICA";
            if (numeroCartilla) numeroCartilla.value = "";
        } else {
            if (estadoCartilla && estadoCartilla.value === "NO_APLICA") {
                estadoCartilla.value = "PENDIENTE";
            }
        }
    }

    function toggleInfonavit() {
        if (!tieneInfonavit) return;

        const enabled = tieneInfonavit.checked;

        infonavitFields.forEach((field) => {
            field.classList.toggle("rh-hidden", !enabled);
        });

        if (!enabled) {
            if (numeroInfonavit) numeroInfonavit.value = "";
            if (descuentoInfonavit) descuentoInfonavit.value = "";
        }
    }

    sexoSelect?.addEventListener("change", toggleCartillaMilitar);
    tieneInfonavit?.addEventListener("change", toggleInfonavit);

    toggleCartillaMilitar();
    toggleInfonavit();
});