document.addEventListener("DOMContentLoaded", function () {

    let enviandoCatalogo = false;


    document.addEventListener(
        "click",
        async function (event) {

            const boton = event.target.closest(
                ".js-cotizacion-detalle-guardar-catalogo"
            );


            if (!boton) {
                return;
            }


            /*
             * Evitamos que el submit ocurra inmediatamente.
             */
            event.preventDefault();


            if (enviandoCatalogo) {
                return;
            }


            const formId =
                boton.getAttribute("form");

            const form =
                formId
                    ? document.getElementById(formId)
                    : null;


            if (!form) {

                console.error(
                    "No se encontró el formulario de la partida."
                );

                return;

            }


            const action =
                boton.getAttribute("formaction");

            const method =
                boton.getAttribute("formmethod")
                || "post";


            if (!action) {
                return;
            }


            const htmlOriginal =
                boton.innerHTML;


            enviandoCatalogo = true;

            boton.disabled = true;

            boton.innerHTML = `
                <span class="spinner-border
                             spinner-border-sm"
                      role="status">
                </span>

                <span>
                    Guardando...
                </span>
            `;


            try {

                /* =========================================
                   GUARDAR CAMBIOS DE LA COTIZACIÓN
                   ========================================= */

                const sistemaGuardado =
                    window.SiPRESCotizacionGuardado;


                if (
                    sistemaGuardado
                    && sistemaGuardado.hayCambiosPendientes()
                ) {

                    const guardadoCorrecto =
                        await sistemaGuardado.guardarCambios({
                            recargar: false,
                        });


                    if (!guardadoCorrecto) {

                        throw new Error(
                            "No se pudo guardar la cotización antes de agregar el concepto al catálogo."
                        );

                    }

                }


                /* =========================================
                   EJECUTAR GUARDAR EN CATÁLOGO
                   ========================================= */

                form.action =
                    action;

                form.method =
                    method;


                /*
                 * submit() intencional:
                 *
                 * ya guardamos cualquier edición pendiente
                 * y ahora queremos ejecutar exclusivamente
                 * el endpoint de Guardar en catálogo.
                 */
                form.submit();


            } catch (error) {

                console.error(
                    error
                );


                window.SiPREsModal.informar({
                    titulo: "No se pudo guardar",
                    mensaje: error.message || "No se pudo guardar el concepto en el catálogo.",
                    variante: "danger",
                });


                enviandoCatalogo = false;

                boton.disabled = false;

                boton.innerHTML =
                    htmlOriginal;

            }

        }
    );

});
