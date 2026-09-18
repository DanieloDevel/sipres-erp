document.addEventListener("DOMContentLoaded", () => {
    const tipo = document.getElementById("id_tipo");
    const cuota = document.getElementById("id_cuota_aviso");
    const periodicidad = document.getElementById("id_periodicidad");
    const numeroDescuentos = document.getElementById("id_numero_descuentos");
    const descuentoQuincenal = document.getElementById("id_descuento_quincenal");
    const camposDescuento = [cuota, periodicidad, numeroDescuentos, descuentoQuincenal];

    function actualizarTipoAviso() {
        if (!tipo) return;
        const esSuspension = tipo.value === "SUSPENSION";
        camposDescuento.forEach((campo) => {
            if (!campo) return;
            campo.closest(".col-md-6")?.classList.toggle("d-none", esSuspension);
            campo.disabled = esSuspension;
            if (esSuspension) campo.value = "";
        });
    }

    function calcularDescuento() {
        if (!cuota || !numeroDescuentos || !descuentoQuincenal) return;
        const monto = Number.parseFloat(cuota.value);
        const partes = Number.parseInt(numeroDescuentos.value, 10);
        if (monto > 0 && partes > 0) {
            descuentoQuincenal.value = (monto / partes).toFixed(2);
        }
    }

    tipo?.addEventListener("change", actualizarTipoAviso);
    cuota?.addEventListener("input", calcularDescuento);
    numeroDescuentos?.addEventListener("input", calcularDescuento);
    actualizarTipoAviso();
});
