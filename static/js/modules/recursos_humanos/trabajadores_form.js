document.addEventListener("DOMContentLoaded", () => {
    const sexoSelect = document.getElementById("id_sexo");
    const cartillaSection = document.getElementById("cartillaSection");
    const estadoCartilla = document.getElementById("id_estado_cartilla_militar");
    const numeroCartilla = document.getElementById("id_numero_cartilla_militar");

    const tieneInfonavit = document.getElementById("id_tiene_credito_infonavit");
    const infonavitFields = document.querySelectorAll(".infonavit-field");
    const numeroInfonavit = document.getElementById("id_numero_credito_infonavit");
    const descuentoInfonavit = document.getElementById("id_descuento_infonavit");

    const areaSelect = document.getElementById("id_area");
    const puestoSelect = document.getElementById("id_puesto");
    const tieneLicencia = document.getElementById(
        "id_tiene_licencia_conducir"
    );
    const avisoLicenciaChofer = document.getElementById(
        "avisoLicenciaChofer"
    );

    function toggleCartillaMilitar() {
        if (!sexoSelect || !cartillaSection) return;

        const isMasculino = sexoSelect.value === "MASCULINO";

        cartillaSection.classList.toggle("ui-hidden", !isMasculino);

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
            field.classList.toggle("ui-hidden", !enabled);
        });

        if (!enabled) {
            if (numeroInfonavit) numeroInfonavit.value = "";
            if (descuentoInfonavit) descuentoInfonavit.value = "";
        }
    }

    function esChoferOperativo() {
        if (!areaSelect || !puestoSelect) return false;

        const areaChoferesId =
            areaSelect.dataset.areaChoferesId;

        const puestoOperativoId =
            puestoSelect.dataset.puestoOperativoId;

        return (
            areaChoferesId &&
            puestoOperativoId &&
            areaSelect.value === areaChoferesId &&
            puestoSelect.value === puestoOperativoId
        );
    }

    function actualizarLicenciaConducir() {
        if (!tieneLicencia) return;

        const obligatorio = esChoferOperativo();

        tieneLicencia.required = obligatorio;

        if (obligatorio) {
            tieneLicencia.checked = true;
        }

        avisoLicenciaChofer?.classList.toggle(
            "d-none",
            !obligatorio
        );
    }

    sexoSelect?.addEventListener("change", toggleCartillaMilitar);
    tieneInfonavit?.addEventListener("change", toggleInfonavit);
    areaSelect?.addEventListener(
    "change",
        actualizarLicenciaConducir
    );

    puestoSelect?.addEventListener(
        "change",
        actualizarLicenciaConducir
    );

    tieneLicencia?.addEventListener("change", () => {
        if (esChoferOperativo() && !tieneLicencia.checked) {
            tieneLicencia.checked = true;
        }
    });

    toggleCartillaMilitar();
    toggleInfonavit();
    actualizarLicenciaConducir();
});