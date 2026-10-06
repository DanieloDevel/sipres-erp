document.addEventListener("DOMContentLoaded", function () {

    const form = document.querySelector(
        ".js-cotizacion-enviar-direccion"
    );

    if (!form) {
        return;
    }


    const boton = form.querySelector(
        ".js-cotizacion-enviar-direccion-btn"
    );

    const texto = form.querySelector(
        ".js-cotizacion-enviar-direccion-texto"
    );


    let enviando = false;


    form.addEventListener(
        "submit",
        async function (event) {

            event.preventDefault();


            if (enviando) {
                return;
            }


            /* =========================================
               1. CONFIRMACIÓN
               ========================================= */

            const mensaje =
                form.dataset.confirmMessage
                ||
                "¿Deseas enviar esta cotización a Dirección?";


            const confirmado = await window.SiPREsModal.confirmar({
                titulo: "Enviar a Dirección",
                mensaje: mensaje,
                variante: "warning",
                textoConfirmar: "Enviar",
            });

            if (!confirmado) return;

            enviando = true;


            const htmlOriginal =
                boton
                    ? boton.innerHTML
                    : "";


            if (boton) {

                boton.disabled = true;

                boton.innerHTML = `
                    <span class="spinner-border
                                 spinner-border-sm"
                          role="status"
                          aria-hidden="true">
                    </span>

                    <span>
                        Procesando...
                    </span>
                `;

            }


            try {

                /* =====================================
                   2. GUARDAR CAMBIOS PENDIENTES
                   ===================================== */

                const sistemaGuardado =
                    window.SiPRESCotizacionGuardado;


                if (
                    sistemaGuardado
                    &&
                    sistemaGuardado.hayCambiosPendientes()
                ) {

                    if (texto) {
                        texto.textContent =
                            "Guardando cambios...";
                    }


                    const guardadoCorrecto =
                        await sistemaGuardado.guardarCambios({
                            recargar: false,
                        });


                    if (!guardadoCorrecto) {

                        throw new Error(
                            "La cotización no se envió a Dirección porque existen cambios que no pudieron guardarse."
                        );

                    }

                }


                /* =====================================
                   3. ENVIAR A DIRECCIÓN
                   ===================================== */

                if (boton) {

                    boton.innerHTML = `
                        <span class="spinner-border
                                     spinner-border-sm"
                              role="status"
                              aria-hidden="true">
                        </span>

                        <span>
                            Enviando a Dirección...
                        </span>
                    `;

                }


                /*
                 * submit() nativo intencional.
                 *
                 * No dispara nuevamente este listener.
                 * Los cambios pendientes ya fueron
                 * guardados.
                 */
                form.submit();


            } catch (error) {

                console.error(error);


                window.SiPREsModal.informar({
                    titulo: "No se pudo enviar",
                    mensaje: error.message || "No se pudo enviar la cotización a Dirección.",
                    variante: "danger",
                });


                enviando = false;


                if (boton) {

                    boton.disabled = false;

                    boton.innerHTML =
                        htmlOriginal;

                }

            }

        }
    );

});
