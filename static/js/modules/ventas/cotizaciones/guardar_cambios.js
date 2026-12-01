document.addEventListener("DOMContentLoaded", function () {

    const botonGuardar = document.querySelector(
        ".js-cotizacion-guardar-cambios"
    );

    if (!botonGuardar) {
        return;
    }

    const saveUrl = botonGuardar.dataset.saveUrl;

    const texto = botonGuardar.querySelector(
        ".js-cotizacion-guardar-texto"
    );

    const icono = botonGuardar.querySelector(
        ".js-cotizacion-guardar-icono"
    );

    const contador = botonGuardar.querySelector(
        ".js-cotizacion-guardar-count"
    );


    const detallesDirty = new Set();

    // La unidad comercial es texto libre, pero siempre en MAYÚSCULAS.
    // El listener en captura normaliza antes de que se marque la fila dirty.
    function normalizarUnidadControl(control) {
        if (!control || control.readOnly || control.disabled) return;
        const original = control.value;
        const mayusculas = original.toUpperCase();
        if (original === mayusculas) return;
        const inicio = control.selectionStart;
        const fin = control.selectionEnd;
        control.value = mayusculas;
        if (inicio !== null && fin !== null) {
            try { control.setSelectionRange(inicio, fin); } catch (_err) { /* Sin selección */ }
        }
    }

    document.addEventListener("input", function (event) {
        if (event.target.matches('[data-cotizador-unidad], #modalConceptoManual input[name="unidad"]')) {
            normalizarUnidadControl(event.target);
        }
    }, true);

    // Servicios antiguos con PZA: propuesta visible y pendiente de guardar.
    // Nunca se modifica una cotización bloqueada ni la base de datos al abrir la página.
    document.querySelectorAll('input[data-cotizador-unidad][data-servicio="1"]')
        .forEach(function (control) {
            if (control.readOnly || control.disabled) return;
            if (!["PZA", ""].includes(control.value.trim().toUpperCase())) return;
            control.value = "SERV";
            control.title = "Sugerencia SERV aplicada; pulsa Guardar cambios para conservarla";
            // Diferimos el evento para que los oyentes del sistema de guardado estén listos.
            queueMicrotask(function () {
                control.dispatchEvent(new Event("input", { bubbles: true }));
            });
        });

    // El formulario de alta manual mantiene la misma normalización.
    const modalManual = document.querySelector("#modalConceptoManual");
    if (modalManual) {
        const tipoManual = modalManual.querySelector('[name="tipo"]');
        const unidadManual = modalManual.querySelector('input[name="unidad"]');
        if (tipoManual && unidadManual) {
            tipoManual.addEventListener("change", function () {
                if (["SERVICIO", "MANO_OBRA"].includes(tipoManual.value)
                    && ["PZA", ""].includes(unidadManual.value.trim().toUpperCase())) {
                    unidadManual.value = "SERV";
                }
            });
        }
    }

    let guardando = false;


    function getCookie(name) {
        if (window.SIPRES_COTIZADOR_CSRF) {
            return window.SIPRES_COTIZADOR_CSRF;
        }
        let cookieValue = null;

        if (
            document.cookie
            && document.cookie !== ""
        ) {
            const cookies =
                document.cookie.split(";");

            for (let cookie of cookies) {
                cookie = cookie.trim();

                if (
                    cookie.startsWith(
                        name + "="
                    )
                ) {
                    cookieValue =
                        decodeURIComponent(
                            cookie.substring(
                                name.length + 1
                            )
                        );

                    break;
                }
            }
        }

        return cookieValue;
    }


    function obtenerDetalleId(control) {
        const formId =
            control.getAttribute("form");

        if (!formId) {
            return null;
        }

        const match = formId.match(
            /^formDetalle(\d+)$/
        );

        if (!match) {
            return null;
        }

        return match[1];
    }


    function buscarFilaCliente(detalleId) {
        return document.querySelector(
            '.js-cotizador-cliente-row'
            + '[data-detalle-id="'
            + detalleId
            + '"]'
        );
    }


    function buscarFilaCosto(detalleId) {
        return document.querySelector(
            '.js-cotizador-costo-row'
            + '[data-detalle-id="'
            + detalleId
            + '"]'
        );
    }


    function marcarFila(detalleId, dirty) {

        const filaCliente =
            buscarFilaCliente(detalleId);

        const filaCosto =
            buscarFilaCosto(detalleId);


        if (filaCliente) {
            filaCliente.classList.toggle(
                "is-dirty",
                dirty
            );
        }


        if (filaCosto) {
            filaCosto.classList.toggle(
                "is-dirty",
                dirty
            );
        }

    }


    function actualizarBoton() {

        const cantidad =
            detallesDirty.size;


        if (guardando) {

            botonGuardar.disabled = true;

            botonGuardar.classList.add(
                "is-saving"
            );

            botonGuardar.classList.remove(
                "btn-primary",
                "btn-outline-secondary"
            );

            botonGuardar.classList.add(
                "btn-primary"
            );

            icono.className =
                "spinner-border spinner-border-sm "
                + "js-cotizacion-guardar-icono";

            texto.textContent =
                "Guardando";

            contador.classList.add(
                "d-none"
            );

            return;
        }


        botonGuardar.classList.remove(
            "is-saving"
        );


        if (cantidad === 0) {

            botonGuardar.disabled = true;

            botonGuardar.classList.remove(
                "btn-primary"
            );

            botonGuardar.classList.add(
                "btn-outline-secondary"
            );

            icono.className =
                "bi bi-check2-circle "
                + "js-cotizacion-guardar-icono";

            texto.textContent =
                "Guardado";

            contador.textContent = "0";

            contador.classList.add(
                "d-none"
            );

            return;
        }


        botonGuardar.disabled = false;

        botonGuardar.classList.remove(
            "btn-outline-secondary"
        );

        botonGuardar.classList.add(
            "btn-primary"
        );

        icono.className =
            "bi bi-save "
            + "js-cotizacion-guardar-icono";

        texto.textContent =
            "Guardar";

        contador.textContent =
            String(cantidad);

        contador.classList.remove(
            "d-none"
        );

    }


    function marcarDirty(detalleId) {

        detalleId = String(
            detalleId
        );

        detallesDirty.add(
            detalleId
        );

        marcarFila(
            detalleId,
            true
        );

        actualizarBoton();

    }


    function obtenerValor(
        detalleId,
        nombre
    ) {

        const control =
            document.querySelector(
                '[form="formDetalle'
                + detalleId
                + '"][name="'
                + nombre
                + '"]'
            );

        if (!control) {
            return null;
        }

        if (control.type === "checkbox") {
            return control.checked;
        }

        return control.value;
    }


    function construirDetalle(detalleId) {

        const resultado = {
            id: Number(detalleId),

            cantidad:
                obtenerValor(
                    detalleId,
                    "cantidad"
                ),

            clave_sat:
                obtenerValor(
                    detalleId,
                    "clave_sat"
                ),

            unidad:
                obtenerValor(
                    detalleId,
                    "unidad"
                ),

            costo_unitario:
                obtenerValor(
                    detalleId,
                    "costo_unitario"
                ),

            precio_unitario:
                obtenerValor(
                    detalleId,
                    "precio_unitario"
                ),

            porcentaje_ganancia:
                obtenerValor(
                    detalleId,
                    "porcentaje_ganancia"
                ),

            sin_costo_adicional:
                obtenerValor(
                    detalleId,
                    "sin_costo_adicional"
                ),
        };


        const nombre =
            obtenerValor(
                detalleId,
                "nombre_concepto"
            );

        const descripcion =
            obtenerValor(
                detalleId,
                "descripcion"
            );


        if (nombre !== null) {
            resultado.nombre_concepto =
                nombre;
        }


        if (descripcion !== null) {
            resultado.descripcion =
                descripcion;
        }


        return resultado;
    }
    function detalleCoincideConPayload(
        detalleId,
        detalleEnviado
    ) {

        const actual =
            construirDetalle(detalleId);


        const campos = [
            "cantidad",
            "clave_sat",
            "unidad",
            "costo_unitario",
            "precio_unitario",
            "porcentaje_ganancia",
            "sin_costo_adicional",
            "nombre_concepto",
            "descripcion",
        ];


        return campos.every(
            function (campo) {

                /*
                 * Si ese campo no existe en ninguno de
                 * los dos objetos, no participa en la
                 * comparación.
                 */
                if (
                    !(campo in actual)
                    &&
                    !(campo in detalleEnviado)
                ) {
                    return true;
                }


                const valorActual =
                    actual[campo] == null
                        ? ""
                        : String(actual[campo]);


                const valorEnviado =
                    detalleEnviado[campo] == null
                        ? ""
                        : String(detalleEnviado[campo]);


                return (
                    valorActual === valorEnviado
                );

            }
        );

    }

    async function guardarCambios(
        opciones = {}
    ) {

        const recargar =
            opciones.recargar !== false;


        if (guardando) {
            return false;
        }


        if (
            detallesDirty.size === 0
        ) {
            return true;
        }


        const ids =
            Array.from(
                detallesDirty
            );


        const payload = {
            detalles: ids.map(
                construirDetalle
            ),
        };


        guardando = true;

        actualizarBoton();


        try {

            const response = await fetch(
                saveUrl,
                {
                    method: "POST",

                    headers: {
                        "Content-Type":
                            "application/json",

                        "X-CSRFToken":
                            getCookie(
                                "csrftoken"
                            ),

                        "X-Requested-With":
                            "XMLHttpRequest",
                    },

                    body: JSON.stringify(
                        payload
                    ),
                }
            );


            const data =
                await response.json();


            if (
                !response.ok
                || !data.ok
            ) {
                let mensaje =
                    data.error
                    || "No se pudieron guardar los cambios.";


                if (
                    Array.isArray(
                        data.errores
                    )
                    && data.errores.length
                ) {
                    const primero =
                        data.errores[0];

                    mensaje +=
                        "\n\nPartida "
                        + primero.partida
                        + ": "
                        + primero.error;
                }


                throw new Error(
                    mensaje
                );
            }


            ids.forEach(
                function (detalleId) {

                    const detalleEnviado =
                        payload.detalles.find(
                            function (detalle) {

                                return (
                                    String(detalle.id)
                                    ===
                                    String(detalleId)
                                );

                            }
                        );


                    /*
                     * Solamente quitamos el estado dirty si
                     * lo que existe actualmente en pantalla
                     * es exactamente lo que acabamos de guardar.
                     *
                     * Esto también protege el caso donde alguien
                     * modifica nuevamente una partida mientras
                     * la petición todavía está en curso.
                     */
                    const sigueIgual =
                        detalleEnviado
                        &&
                        detalleCoincideConPayload(
                            detalleId,
                            detalleEnviado
                        );


                    if (sigueIgual) {

                        detallesDirty.delete(
                            String(detalleId)
                        );

                        marcarFila(
                            detalleId,
                            false
                        );

                    }

                }
            );


            guardando = false;

            actualizarBoton();


            if (recargar) {

                window.location.reload();

            }


            return true;


        } catch (error) {

            console.error(
                error
            );

            guardando = false;

            actualizarBoton();


            window.SiPREsModal.informar({
                titulo: "No se pudo guardar",
                mensaje: error.message || "No se pudieron guardar los cambios.",
                variante: "danger",
            });


            return false;

        }

    }


    /* =====================================================
       DETECTAR CAMBIOS
       ===================================================== */

    document.addEventListener(
        "input",
        function (event) {

            const control =
                event.target;

            if (
                !control.matches(
                    "input[form^='formDetalle'], "
                    + "textarea[form^='formDetalle'], "
                    + "select[form^='formDetalle']"
                )
            ) {
                return;
            }


            const detalleId =
                obtenerDetalleId(
                    control
                );


            if (!detalleId) {
                return;
            }


            marcarDirty(
                detalleId
            );

        }
    );


    document.addEventListener(
        "change",
        function (event) {

            const control =
                event.target;

            if (
                !control.matches(
                    "input[form^='formDetalle'], "
                    + "textarea[form^='formDetalle'], "
                    + "select[form^='formDetalle']"
                )
            ) {
                return;
            }


            const detalleId =
                obtenerDetalleId(
                    control
                );


            if (detalleId) {
                marcarDirty(
                    detalleId
                );
            }

        }
    );


    /* =====================================================
       BOTÓN SUPERIOR
       ===================================================== */

    botonGuardar.addEventListener(
        "click",
        function () {

            guardarCambios(
                {
                    recargar: true,
                }
            );

        }
    );

    /* =====================================================
       ENTER EN CAMPOS DE PARTIDA
       ===================================================== */

    /*
     * Los campos de las partidas siguen asociados a
     * formDetalle<ID>.
     *
     * El navegador intenta enviar ese formulario al
     * presionar Enter dentro de un input.
     *
     * Ahora el guardado es global, por lo que Enter
     * NO debe enviar ningún formulario.
     *
     * Importante:
     * - Los textarea conservan Enter para saltos de línea.
     * - Ctrl+S / Cmd+S sigue siendo el atajo para guardar.
     */

    document.addEventListener(
        "keydown",
        function (event) {

            if (event.key !== "Enter") {
                return;
            }


            const control = event.target;


            /*
             * Solamente interceptamos inputs.
             * No textarea, porque ahí Enter debe crear
             * una nueva línea.
             */
            if (!(control instanceof HTMLInputElement)) {
                return;
            }


            const formId =
                control.getAttribute("form");


            if (
                !formId
                || !formId.startsWith("formDetalle")
            ) {
                return;
            }


            /*
             * Impedir submit implícito del formulario.
             */
            event.preventDefault();
            event.stopPropagation();

        }
    );
    /* =====================================================
       CTRL + S / CMD + S
       ===================================================== */

    document.addEventListener(
        "keydown",
        function (event) {

            const esGuardar =
                (
                    event.ctrlKey
                    || event.metaKey
                )
                &&
                event.key.toLowerCase()
                === "s";


            if (!esGuardar) {
                return;
            }


            /*
             * Evitamos "Guardar página como..."
             * del navegador.
             */
            event.preventDefault();


            /*
             * Si hay un modal abierto no hacemos
             * guardado global, porque puede tratarse
             * del formulario de configuración,
             * concepto manual, etc.
             */
            if (
                document.querySelector(
                    ".modal.show"
                )
            ) {
                return;
            }


            guardarCambios(
                {
                    recargar: true,
                }
            );

        }
    );


    /* =====================================================
       ADVERTENCIA DE SALIDA
       ===================================================== */

    window.addEventListener(
        "beforeunload",
        function (event) {

            if (
                detallesDirty.size === 0
                || guardando
            ) {
                return;
            }


            event.preventDefault();

            event.returnValue = "";

        }
    );


    /* =====================================================
       API PARA OTRAS FUNCIONES DEL COTIZADOR
       ===================================================== */

    window.SiPRESCotizacionGuardado = {

        hayCambiosPendientes() {
            return (
                detallesDirty.size > 0
            );
        },


        guardarCambios(
            opciones = {}
        ) {
            return guardarCambios(
                opciones
            );
        },

    };


    actualizarBoton();

});
