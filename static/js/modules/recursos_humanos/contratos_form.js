document.addEventListener("DOMContentLoaded", () => {
    const tipoContratoSelect = document.getElementById("id_tipo_contrato");
    const trabajadorSelect = document.getElementById("id_trabajador");
    const confirmarBox = document.getElementById("confirmarSinPruebaBox");
    const confirmarCheck = document.getElementById("id_confirmar_sin_prueba");

    let trabajadoresConPrueba = [];
    const dataElement = document.getElementById("trabajadoresConPruebaData");
    if (dataElement) {
        try {
            trabajadoresConPrueba = JSON.parse(dataElement.textContent).map(String);
        } catch (e) {
            trabajadoresConPrueba = [];
        }
    }

    function toggleConfirmacion() {
        if (!tipoContratoSelect || !confirmarBox || !trabajadorSelect) return;

        const esContratoAnual = tipoContratoSelect.value === "CONTRATO_1_ANIO";
        const trabajadorId = trabajadorSelect.value;
        const tienePruebaPrevia = trabajadorId && trabajadoresConPrueba.includes(String(trabajadorId));

        const debeMostrarAdvertencia = esContratoAnual && trabajadorId && !tienePruebaPrevia;

        confirmarBox.classList.toggle("rh-hidden", !debeMostrarAdvertencia);

        if (!debeMostrarAdvertencia && confirmarCheck) {
            confirmarCheck.checked = false;
        }
    }

    tipoContratoSelect?.addEventListener("change", toggleConfirmacion);
    trabajadorSelect?.addEventListener("change", toggleConfirmacion);

    toggleConfirmacion();
});