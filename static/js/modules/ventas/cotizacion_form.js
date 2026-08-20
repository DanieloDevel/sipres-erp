(() => {
    "use strict";

    document.addEventListener("DOMContentLoaded", () => {

        /* =====================================================
           FECHA DE HOY
        ===================================================== */

        const inputFecha =
            document.getElementById("id_fecha");

        const botonHoy =
            document.getElementById("btnCotizacionFechaHoy");

        if (inputFecha && botonHoy) {

            botonHoy.addEventListener("click", () => {
                const hoy = new Date();

                const anio = hoy.getFullYear();

                const mes = String(
                    hoy.getMonth() + 1
                ).padStart(2, "0");

                const dia = String(
                    hoy.getDate()
                ).padStart(2, "0");

                inputFecha.value =
                    `${anio}-${mes}-${dia}`;

                inputFecha.dispatchEvent(
                    new Event("change", {
                        bubbles: true,
                    })
                );

                inputFecha.focus();
            });
        }


        /* =====================================================
           SUGERENCIA LOCAL DE ASUNTO
        ===================================================== */

        const inputAsunto =
            document.getElementById("id_asunto");

        const botonUsarSugerencia =
            document.getElementById(
                "btnUsarSugerenciaAsunto"
            );

        const modalElemento =
            document.getElementById(
                "modalSugerirAsunto"
            );

        if (
            inputAsunto &&
            botonUsarSugerencia &&
            modalElemento
        ) {

            botonUsarSugerencia.addEventListener(
                "click",
                () => {

                    const seleccionada =
                        document.querySelector(
                            ".js-sugerencia-asunto:checked"
                        );

                    if (!seleccionada) {
                        return;
                    }

                    inputAsunto.value =
                        seleccionada.value;

                    inputAsunto.dispatchEvent(
                        new Event("input", {
                            bubbles: true,
                        })
                    );

                    inputAsunto.dispatchEvent(
                        new Event("change", {
                            bubbles: true,
                        })
                    );

                    if (
                        typeof bootstrap !== "undefined"
                    ) {
                        const modal =
                            bootstrap.Modal.getOrCreateInstance(
                                modalElemento
                            );

                        modal.hide();
                    }

                    window.setTimeout(() => {
                        inputAsunto.focus();

                        inputAsunto.setSelectionRange(
                            inputAsunto.value.length,
                            inputAsunto.value.length
                        );
                    }, 250);
                }
            );
        }

    });
})();