document.addEventListener("DOMContentLoaded", function () {
    configurarPreviewVacacionesEmpleado();
    configurarBusquedaVacacionesRH();
});


function configurarPreviewVacacionesEmpleado() {
    const fechaInicio = document.getElementById("id_fecha_inicio");
    const fechaFin = document.getElementById("id_fecha_fin");
    const fechaReintegro = document.getElementById("id_fecha_reintegro");
    const diasSolicitados = document.getElementById("id_dias_solicitados");

    const previewBox = document.getElementById("vacacionesPreviewBox");
    const previewError = document.getElementById("vacacionesPreviewError");

    const previewDiasAsignados = document.getElementById("previewDiasAsignados");
    const previewDiasUsados = document.getElementById("previewDiasUsados");
    const previewDiasDisponibles = document.getElementById("previewDiasDisponibles");
    const previewDiasSolicitud = document.getElementById("previewDiasSolicitud");
    const previewDiasRestantesSiEnvia = document.getElementById("previewDiasRestantesSiEnvia");
    const previewFechaReintegro = document.getElementById("previewFechaReintegro");
    const previewPeriodo = document.getElementById("previewPeriodo");

    if (!fechaInicio || !fechaFin) {
        return;
    }

    if (fechaReintegro) {
        fechaReintegro.readOnly = true;
    }

    if (diasSolicitados) {
        diasSolicitados.readOnly = true;
    }

    function limpiarPreview() {
        if (previewBox) {
            previewBox.style.display = "none";
        }

        if (previewError) {
            previewError.style.display = "none";
            previewError.textContent = "";
        }

        if (fechaReintegro) {
            fechaReintegro.value = "";
        }

        if (diasSolicitados) {
            diasSolicitados.value = "";
        }
    }

    async function calcularPreview() {
        const inicio = fechaInicio.value;
        const fin = fechaFin.value;

        limpiarPreview();

        if (!inicio || !fin) {
            return;
        }

        const url = `/mi-espacio/vacaciones/preview/?fecha_inicio=${encodeURIComponent(inicio)}&fecha_fin=${encodeURIComponent(fin)}`;

        try {
            const response = await fetch(url, {
                headers: {
                    "X-Requested-With": "XMLHttpRequest"
                }
            });

            const data = await response.json();

            if (!response.ok || !data.ok) {
                throw new Error(data.error || "No se pudo calcular la solicitud.");
            }

            if (fechaReintegro) {
                fechaReintegro.value = data.fecha_reintegro;
            }

            if (diasSolicitados) {
                diasSolicitados.value = data.dias_solicitados;
            }

            if (previewDiasAsignados) {
                previewDiasAsignados.textContent = data.dias_asignados_anio;
            }

            if (previewDiasUsados) {
                previewDiasUsados.textContent = data.dias_usados;
            }

            if (previewDiasDisponibles) {
                previewDiasDisponibles.textContent = data.dias_disponibles_actuales;
            }

            if (previewDiasSolicitud) {
                previewDiasSolicitud.textContent = data.dias_solicitud;
            }

            if (previewDiasRestantesSiEnvia) {
                previewDiasRestantesSiEnvia.textContent = data.dias_restantes_si_envia;
            }

            if (previewFechaReintegro) {
                previewFechaReintegro.textContent = data.fecha_reintegro_texto;
            }

            if (previewPeriodo) {
                previewPeriodo.textContent = `${data.periodo_anual_inicio} al ${data.periodo_anual_fin}`;
            }

            if (previewBox) {
                previewBox.style.display = "block";
            }

        } catch (error) {
            if (previewError) {
                previewError.textContent = error.message;
                previewError.style.display = "block";
            }
        }
    }

    fechaInicio.addEventListener("change", calcularPreview);
    fechaFin.addEventListener("change", calcularPreview);
}


function configurarBusquedaVacacionesRH() {
    const searchInput = document.getElementById("vacacionesSearch");

    if (!searchInput) {
        return;
    }

    searchInput.addEventListener("input", function () {
        const query = this.value.trim().toLowerCase();
        const items = document.querySelectorAll(".ui-vacacion-row[data-search]");

        items.forEach(function (item) {
            const text = item.dataset.search.toLowerCase();

            if (text.includes(query)) {
                item.style.display = "";
            } else {
                item.style.display = "none";
            }
        });
    });
}