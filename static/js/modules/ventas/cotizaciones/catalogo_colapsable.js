document.addEventListener("DOMContentLoaded", function () {

    const workspace = document.getElementById(
        "cotizadorWorkspace"
    );

    if (!workspace) {
        return;
    }

    const botones = document.querySelectorAll(
        ".js-cotizador-catalogo-toggle"
    );

    if (!botones.length) {
        return;
    }


    const STORAGE_KEY =
        "sipres_ventas_cotizador_catalogo_colapsado";


    function esPantallaCompacta() {
        return window.matchMedia(
            "(max-width: 1300px)"
        ).matches;
    }


    function actualizarBotones(colapsado) {

        botones.forEach(function (boton) {

            boton.setAttribute(
                "aria-expanded",
                colapsado ? "false" : "true"
            );

        });

    }


    function aplicarEstado(colapsado, guardar = true) {

        /*
         * En pantallas donde el workspace ya es vertical
         * dejamos el catálogo visible.
         */
        if (esPantallaCompacta()) {

            workspace.classList.remove(
                "is-catalog-collapsed"
            );

            actualizarBotones(false);

            return;
        }


        workspace.classList.toggle(
            "is-catalog-collapsed",
            colapsado
        );

        actualizarBotones(
            colapsado
        );


        if (guardar) {

            localStorage.setItem(
                STORAGE_KEY,
                colapsado ? "1" : "0"
            );

        }


        /*
         * El cotizador ya tiene lógica que responde al
         * resize para ajustar filas y otros elementos.
         * La ejecutamos después de cambiar las columnas.
         */
        window.setTimeout(
            function () {

                window.dispatchEvent(
                    new Event("resize")
                );

            },
            220
        );

    }


    /*
     * Recuperar preferencia anterior.
     */

    const estadoGuardado =
        localStorage.getItem(STORAGE_KEY);

    const iniciarColapsado =
        estadoGuardado === "1";


    aplicarEstado(
        iniciarColapsado,
        false
    );


    /*
     * Toggle.
     */

    botones.forEach(function (boton) {

        boton.addEventListener(
            "click",
            function () {

                const colapsadoActual =
                    workspace.classList.contains(
                        "is-catalog-collapsed"
                    );


                aplicarEstado(
                    !colapsadoActual
                );

            }
        );

    });


    /*
     * Si cambia el tamaño de ventana, aplicar nuevamente
     * el comportamiento correspondiente.
     */

    let resizeTimer = null;

    window.addEventListener(
        "resize",
        function () {

            clearTimeout(
                resizeTimer
            );

            resizeTimer = setTimeout(
                function () {

                    if (esPantallaCompacta()) {

                        workspace.classList.remove(
                            "is-catalog-collapsed"
                        );

                        actualizarBotones(false);

                        return;
                    }


                    const guardado =
                        localStorage.getItem(
                            STORAGE_KEY
                        ) === "1";


                    workspace.classList.toggle(
                        "is-catalog-collapsed",
                        guardado
                    );

                    actualizarBotones(
                        guardado
                    );

                },
                120
            );

        }
    );

});