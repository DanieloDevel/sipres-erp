document.addEventListener("DOMContentLoaded", () => {
    const rfcInput = document.getElementById("id_rfc");
    const nombreComercialInput = document.getElementById("id_nombre_comercial");
    const razonSocialInput = document.getElementById("id_razon_social");
    const representanteInput = document.getElementById("id_representante_legal");
    const lugarFirmaInput = document.getElementById("id_lugar_firma");

    function cleanExtraSpaces(value) {
        return value.replace(/\s+/g, " ").trim();
    }

    if (rfcInput) {
        rfcInput.addEventListener("input", () => {
            rfcInput.value = rfcInput.value
                .toUpperCase()
                .replace(/\s+/g, "");
        });
    }

    const textInputs = [
        nombreComercialInput,
        razonSocialInput,
        representanteInput,
        lugarFirmaInput,
    ];

    textInputs.forEach((input) => {
        if (!input) return;

        input.addEventListener("blur", () => {
            input.value = cleanExtraSpaces(input.value);
        });
    });
});