document.addEventListener("DOMContentLoaded", () => {
    const inicio = document.getElementById("id_fecha_inicio");
    const fin = document.getElementById("id_fecha_fin");
    const preview = document.getElementById("diasIncapacidadPreview");

    function calcularDias() {
        if (!inicio || !fin || !preview) return;

        if (!inicio.value || !fin.value) {
            preview.textContent = "Días calculados: —";
            return;
        }

        const fechaInicio = new Date(inicio.value + "T00:00:00");
        const fechaFin = new Date(fin.value + "T00:00:00");

        if (fechaFin < fechaInicio) {
            preview.textContent = "La fecha de término no puede ser menor que la fecha de inicio.";
            return;
        }

        const diffMs = fechaFin - fechaInicio;
        const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24)) + 1;

        preview.textContent = `Días calculados: ${diffDays}`;
    }

    inicio?.addEventListener("change", calcularDias);
    fin?.addEventListener("change", calcularDias);

    calcularDias();
}); 