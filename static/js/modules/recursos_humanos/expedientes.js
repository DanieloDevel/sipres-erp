document.addEventListener("DOMContentLoaded", function () {
    configurarBusquedaExpedientes();
    configurarCheckboxesDocumentos();
    configurarDescargaReporteDocumentos();
});


function configurarBusquedaExpedientes() {
    const searchInput = document.getElementById("expedienteSearch");
    const rows = document.querySelectorAll(".ui-table tbody tr[data-search]");

    if (!searchInput || !rows.length) {
        return;
    }

    function normalizeText(value) {
        return String(value || "")
            .toLowerCase()
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .trim();
    }

    searchInput.addEventListener("input", function () {
        const query = normalizeText(searchInput.value);

        rows.forEach(function (row) {
            const searchableText = normalizeText(row.dataset.search || "");
            row.style.display = searchableText.includes(query) ? "" : "none";
        });
    });
}


function configurarCheckboxesDocumentos() {
    const btnSeleccionarTodos = document.getElementById("btnSeleccionarTodosDocumentos");
    const btnLimpiar = document.getElementById("btnLimpiarDocumentos");
    const checks = document.querySelectorAll(".documento-reporte-check");

    if (btnSeleccionarTodos) {
        btnSeleccionarTodos.addEventListener("click", function () {
            checks.forEach(function (check) {
                check.checked = true;
            });
        });
    }

    if (btnLimpiar) {
        btnLimpiar.addEventListener("click", function () {
            checks.forEach(function (check) {
                check.checked = false;
            });
        });
    }
}


function configurarDescargaReporteDocumentos() {
    const formReporte = document.querySelector('form[data-export-download="true"]');
    const iframeReporte = document.getElementById("iframeReporteDocumentosFaltantes");

    if (!formReporte || !iframeReporte) {
        return;
    }

    let descargaSolicitada = false;
    let temporizadorSeguridad = null;

    formReporte.addEventListener("submit", function () {
        descargaSolicitada = true;

        if (temporizadorSeguridad) {
            clearTimeout(temporizadorSeguridad);
        }

        /*
         * Respaldo:
         * Si el iframe no dispara load por alguna respuesta especial del navegador,
         * cerramos el loader después de unos segundos.
         */
        temporizadorSeguridad = setTimeout(function () {
            if (descargaSolicitada) {
                descargaSolicitada = false;
                window.SiPREsModal.informar({ titulo: "Reporte generado", mensaje: "Si la descarga no inició, revisa la carpeta de descargas o intenta nuevamente.", variante: "info" });
                cerrarLoaderGlobal();
                reactivarBotonesFormulario(formReporte);
            }
        }, 8000);
    });

    iframeReporte.addEventListener("load", function () {
        if (!descargaSolicitada) {
            return;
        }

        descargaSolicitada = false;

        if (temporizadorSeguridad) {
            clearTimeout(temporizadorSeguridad);
            temporizadorSeguridad = null;
        }

        setTimeout(function () {
            window.SiPREsModal.informar({ titulo: "Reporte generado", mensaje: "La descarga iniciará en un momento.", variante: "success" });
            cerrarLoaderGlobal();
            reactivarBotonesFormulario(formReporte);
        }, 700);
    });
}


function cerrarLoaderGlobal() {
    if (window.SiPREsLoader && typeof window.SiPREsLoader.hide === "function") {
        window.SiPREsLoader.hide();
        return;
    }

    const loader = document.getElementById("sipresGlobalLoader");

    if (loader) {
        loader.classList.add("d-none");
    }
}


function reactivarBotonesFormulario(form) {
    if (!form) {
        return;
    }

    const buttons = form.querySelectorAll("button[type='submit'], input[type='submit']");

    buttons.forEach(function (button) {
        button.disabled = false;
        button.classList.remove("disabled");
    });
}
