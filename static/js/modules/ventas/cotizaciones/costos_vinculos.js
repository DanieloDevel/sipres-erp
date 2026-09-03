document.addEventListener("DOMContentLoaded", function () {

    const workspace = document.getElementById(
        "cotizadorWorkspace"
    );

    const capa = document.getElementById(
        "cotizadorCostConnectors"
    );

    if (!workspace || !capa) {
        return;
    }


    const clientes = new Map();
    const costos = new Map();
    const conectores = new Map();


    function cargarFilas() {

        clientes.clear();
        costos.clear();

        document.querySelectorAll(
            ".js-cotizador-cliente-row[data-detalle-id]"
        ).forEach(function (fila) {

            clientes.set(
                String(fila.dataset.detalleId),
                fila
            );

        });


        document.querySelectorAll(
            ".js-cotizador-costo-row[data-detalle-id]"
        ).forEach(function (fila) {

            costos.set(
                String(fila.dataset.detalleId),
                fila
            );

        });

    }


    function dibujarConectores() {

        capa.innerHTML = "";
        conectores.clear();


        if (
            window.matchMedia(
                "(max-width: 1300px)"
            ).matches
        ) {
            return;
        }


        const workspaceRect =
            workspace.getBoundingClientRect();


        clientes.forEach(
            function (filaCliente, detalleId) {

                const filaCosto =
                    costos.get(detalleId);

                if (!filaCosto) {
                    return;
                }


                const clienteRect =
                    filaCliente.getBoundingClientRect();

                const costoRect =
                    filaCosto.getBoundingClientRect();


                /*
                 * Empieza ligeramente antes del borde
                 * de Partidas y termina ligeramente
                 * dentro del borde de Costos.
                 */

                const inicioX =
                    clienteRect.right
                    - workspaceRect.left
                    - 3;

                const finX =
                    costoRect.left
                    - workspaceRect.left
                    + 4;


                const ancho =
                    finX - inicioX;


                if (ancho <= 5) {
                    return;
                }


                /*
                 * Centro vertical de ambas filas.
                 */

                const centroCliente =
                    clienteRect.top
                    + clienteRect.height / 2;

                const centroCosto =
                    costoRect.top
                    + costoRect.height / 2;


                const centroY =
                    (
                        centroCliente
                        + centroCosto
                    ) / 2
                    - workspaceRect.top;


                const conector =
                    document.createElement("span");


                conector.className =
                    "cotizador-cost-connector";


                conector.dataset.detalleId =
                    detalleId;


                conector.style.left =
                    `${inicioX}px`;

                conector.style.top =
                    `${centroY}px`;

                conector.style.width =
                    `${ancho}px`;


                capa.appendChild(
                    conector
                );


                conectores.set(
                    detalleId,
                    conector
                );

            }
        );

    }


    function activar(detalleId) {

        detalleId = String(
            detalleId
        );

        const cliente =
            clientes.get(detalleId);

        const costo =
            costos.get(detalleId);

        const conector =
            conectores.get(detalleId);


        if (cliente) {
            cliente.classList.add(
                "is-cost-linked"
            );
        }

        if (costo) {
            costo.classList.add(
                "is-cost-linked"
            );
        }

        if (conector) {
            conector.classList.add(
                "is-active"
            );
        }

    }


    function desactivar(detalleId) {

        detalleId = String(
            detalleId
        );

        const cliente =
            clientes.get(detalleId);

        const costo =
            costos.get(detalleId);

        const conector =
            conectores.get(detalleId);


        if (cliente) {
            cliente.classList.remove(
                "is-cost-linked"
            );
        }

        if (costo) {
            costo.classList.remove(
                "is-cost-linked"
            );
        }

        if (conector) {
            conector.classList.remove(
                "is-active"
            );
        }

    }


    function registrarFila(fila) {

        const detalleId =
            fila.dataset.detalleId;

        if (!detalleId) {
            return;
        }


        fila.addEventListener(
            "mouseenter",
            function () {
                activar(detalleId);
            }
        );


        fila.addEventListener(
            "mouseleave",
            function () {
                desactivar(detalleId);
            }
        );


        fila.addEventListener(
            "focusin",
            function () {
                activar(detalleId);
            }
        );


        fila.addEventListener(
            "focusout",
            function () {

                setTimeout(
                    function () {

                        const cliente =
                            clientes.get(
                                String(detalleId)
                            );

                        const costo =
                            costos.get(
                                String(detalleId)
                            );


                        const sigueActivo =
                            (
                                cliente
                                && cliente.contains(
                                    document.activeElement
                                )
                            )
                            ||
                            (
                                costo
                                && costo.contains(
                                    document.activeElement
                                )
                            );


                        if (!sigueActivo) {
                            desactivar(
                                detalleId
                            );
                        }

                    },
                    0
                );

            }
        );

    }


    cargarFilas();


    clientes.forEach(
        registrarFila
    );

    costos.forEach(
        registrarFila
    );


    /*
     * Esperamos a que cotizador.js termine de
     * sincronizar alturas.
     */

    setTimeout(
        dibujarConectores,
        150
    );


    let resizeTimer = null;


    window.addEventListener(
        "resize",
        function () {

            clearTimeout(
                resizeTimer
            );

            resizeTimer = setTimeout(
                dibujarConectores,
                100
            );

        }
    );


    /*
     * Si cambia la altura de una descripción,
     * se recalcula automáticamente la flecha.
     */

    if ("ResizeObserver" in window) {

        const observer =
            new ResizeObserver(
                function () {

                    clearTimeout(
                        resizeTimer
                    );

                    resizeTimer = setTimeout(
                        dibujarConectores,
                        60
                    );

                }
            );


        clientes.forEach(
            function (fila) {
                observer.observe(fila);
            }
        );


        costos.forEach(
            function (fila) {
                observer.observe(fila);
            }
        );

    }

});