(() => {
    "use strict";

    document.addEventListener("DOMContentLoaded", () => {

        /* =====================================================
   ACTUALIZAR COTIZACIÓN
===================================================== */

        const botonActualizarCotizacion = document.getElementById(
            "btnActualizarCotizacion"
        );

        if (botonActualizarCotizacion) {
            botonActualizarCotizacion.addEventListener(
                "click",
                () => {
                    const icono =
                        botonActualizarCotizacion.querySelector("i");

                    botonActualizarCotizacion.disabled = true;

                    if (icono) {
                        icono.classList.add("cotizacion-refresh-spin");
                    }

                    window.location.reload();
                }
            );
        }   

        const modalElemento = document.getElementById(
            "modalConfiguracionCotizacion"
        );

        const form = document.getElementById(
            "formConfiguracionCotizacion"
        );

        if (!modalElemento || !form) {
            return;
        }


        const botonGuardar = document.getElementById(
            "btnGuardarConfiguracionCotizacion"
        );

        const botonRestaurar = document.getElementById(
            "btnRestaurarCondicionesCotizacion"
        );

        const errorContenedor = document.getElementById(
            "cotizacionConfiguracionError"
        );

        const condicionesInput = document.getElementById(
            "configCotizacionCondiciones"
        );

        const condicionesPredeterminadas = document.getElementById(
            "cotizacionCondicionesPredeterminadas"
        );

        const vigenciaInput = document.getElementById(
            "configCotizacionVigencia"
        );

        const tiempoEntregaInput = document.getElementById(
            "configCotizacionTiempoEntrega"
        );

        const normalGuardar = botonGuardar?.querySelector(
            ".js-config-save-normal"
        );

        const loadingGuardar = botonGuardar?.querySelector(
            ".js-config-save-loading"
        );


        function mostrarError(mensaje) {
            errorContenedor.textContent =
                mensaje || "Ocurrió un error inesperado.";

            errorContenedor.classList.remove("d-none");
        }


        function ocultarError() {
            errorContenedor.classList.add("d-none");
            errorContenedor.textContent = "";
        }


        function establecerGuardando(guardando) {
            if (!botonGuardar) {
                return;
            }

            botonGuardar.disabled = guardando;

            normalGuardar?.classList.toggle(
                "d-none",
                guardando
            );

            loadingGuardar?.classList.toggle(
                "d-none",
                !guardando
            );
        }


        /* =====================================================
           RESTAURAR CONDICIONES
        ===================================================== */

        botonRestaurar?.addEventListener(
            "click",
            () => {

                if (
                    !condicionesInput ||
                    !condicionesPredeterminadas
                ) {
                    return;
                }

                const vigencia =
                    vigenciaInput?.value.trim() || "10";

                const tiempoEntrega =
                    tiempoEntregaInput?.value.trim()
                    || "Programado";

                let texto =
                    condicionesPredeterminadas.value;

                texto = texto.replaceAll(
                    "{vigencia}",
                    vigencia
                );

                texto = texto.replaceAll(
                    "{tiempo_entrega}",
                    tiempoEntrega
                );

                condicionesInput.value = texto;

                condicionesInput.dispatchEvent(
                    new Event(
                        "input",
                        {
                            bubbles: true,
                        }
                    )
                );

                condicionesInput.focus();
            }
        );


        /* =====================================================
           GUARDAR CONFIGURACIÓN
        ===================================================== */

        form.addEventListener(
            "submit",
            async (evento) => {

                evento.preventDefault();

                ocultarError();

                if (!form.reportValidity()) {
                    return;
                }

                establecerGuardando(true);

                try {
                    const cuerpo = new FormData(form);

                    const respuesta = await fetch(
                        form.dataset.url,
                        {
                            method: "POST",
                            credentials: "same-origin",

                            headers: {
                                "X-Requested-With":
                                    "XMLHttpRequest",

                                "Accept":
                                    "application/json",
                            },

                            body: cuerpo,
                        }
                    );


                    let datos = {};

                    try {
                        datos = await respuesta.json();

                    } catch (errorJSON) {
                        throw new Error(
                            "El servidor devolvió una respuesta no válida."
                        );
                    }


                    if (!respuesta.ok || !datos.ok) {
                        throw new Error(
                            datos.error ||
                            "No se pudo guardar la configuración."
                        );
                    }


                    /*
                     * Recargamos toda la cotización porque pueden
                     * haber cambiado:
                     *
                     * - ganancias,
                     * - precios,
                     * - subtotal,
                     * - IVA,
                     * - total,
                     * - validación.
                     */
                    window.location.reload();


                } catch (error) {
                    console.error(error);

                    mostrarError(
                        error.message ||
                        "No se pudo guardar la configuración."
                    );

                } finally {
                    establecerGuardando(false);
                }

            }
        );

    });
})();