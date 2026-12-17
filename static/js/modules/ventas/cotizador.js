document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector(".js-cotizador-catalogo-filtros");
    const inputs = document.querySelectorAll(".js-cotizador-catalogo-auto-submit");

    if (form && inputs.length) {
        let timer = null;

        inputs.forEach(function (input) {
            input.addEventListener("input", function () {
                clearTimeout(timer);

                timer = setTimeout(function () {
                    form.submit();
                }, 450);
            });

            input.addEventListener("change", function () {
                form.submit();
            });
        });
    }

    function sincronizarAlturaFilasCostos() {
        const filasCliente = document.querySelectorAll(".js-cotizador-cliente-row");

        filasCliente.forEach(function (filaCliente) {
            const detalleId = filaCliente.dataset.detalleId;

            if (!detalleId) {
                return;
            }

            const filaCosto = document.querySelector(
                '.js-cotizador-costo-row[data-detalle-id="' + detalleId + '"]'
            );

            if (!filaCosto) {
                return;
            }

            filaCosto.style.height = "auto";

            const alturaCliente = filaCliente.getBoundingClientRect().height;

            filaCosto.style.height = alturaCliente + "px";
        });
    }

    sincronizarAlturaFilasCostos();

    window.addEventListener("resize", function () {
        sincronizarAlturaFilasCostos();
    });

    const imagenes = document.querySelectorAll(".cotizador-partida-img, .ventas-product-thumb");

    imagenes.forEach(function (imagen) {
        if (imagen.complete) {
            sincronizarAlturaFilasCostos();
        } else {
            imagen.addEventListener("load", function () {
                sincronizarAlturaFilasCostos();
            });
        }
    });
    /* =========================
   DRAG AND DROP COTIZADOR
   Versión por eventos globales
========================= */

    (function () {
        const zonaDrop = document.querySelector(".js-cotizador-drop-zone");

        if (!zonaDrop) {
            return;
        }

        let dragActivo = false;
        let formIdActivo = null;
        let handleActivo = null;
        let ghost = null;

        function crearGhost(handle, event) {
            const nuevoGhost = document.createElement("div");
            nuevoGhost.className = "cotizador-drag-ghost";

            const nombreProducto = handle.dataset.productoNombre || "Agregar a cotización";

            const icono = document.createElement("i");
            icono.className = "bi bi-grip-vertical";
            const etiqueta = document.createElement("span");
            etiqueta.textContent = nombreProducto;
            nuevoGhost.append(icono, etiqueta);

            document.body.appendChild(nuevoGhost);

            nuevoGhost.style.left = event.clientX + 14 + "px";
            nuevoGhost.style.top = event.clientY + 14 + "px";

            return nuevoGhost;
        }

        function moverGhost(event) {
            if (!ghost) {
                return;
            }

            ghost.style.left = event.clientX + 14 + "px";
            ghost.style.top = event.clientY + 14 + "px";
        }

        function limpiarDrag() {
            dragActivo = false;
            formIdActivo = null;

            if (handleActivo) {
                handleActivo.classList.remove("is-dragging");
            }

            handleActivo = null;

            if (zonaDrop) {
                zonaDrop.classList.remove("is-drag-active");
                zonaDrop.classList.remove("is-drag-over");
                zonaDrop.classList.remove("is-drop-submitting");
            }

            if (ghost) {
                ghost.remove();
                ghost = null;
            }

            document.body.classList.remove("cotizador-dnd-active");
        }

        function cursorSobreZonaDrop(event) {
            if (!zonaDrop) {
                return false;
            }

            const rect = zonaDrop.getBoundingClientRect();

            return (
                event.clientX >= rect.left &&
                event.clientX <= rect.right &&
                event.clientY >= rect.top &&
                event.clientY <= rect.bottom
            );
        }

        function enviarFormulario(formId) {
            const form = document.getElementById(formId);

            if (!form) {
                limpiarDrag();
                return;
            }

            const boton = form.querySelector('button[type="submit"]');

            if (boton && boton.disabled) {
                limpiarDrag();
                return;
            }

            zonaDrop.classList.add("is-drop-submitting");

            if (form.requestSubmit) {
                form.requestSubmit();
            } else {
                form.submit();
            }
        }

        document.addEventListener("mousedown", function (event) {
            console.log("mousedown detectado", event.target);

            const handle = event.target.closest(".js-cotizador-drag-handle");

            if (handle) {
                console.log("agarradera detectada", handle.dataset.formId, handle.dataset.productoNombre);
            }

            if (!handle) {
                return;
            }

            if (event.button !== 0) {
                return;
            }

            const formId = handle.dataset.formId;

            if (!formId) {
                return;
            }

            const form = document.getElementById(formId);

            if (!form) {
                return;
            }

            const boton = form.querySelector('button[type="submit"]');

            if (boton && boton.disabled) {
                return;
            }

            event.preventDefault();

            dragActivo = true;
            formIdActivo = formId;
            handleActivo = handle;

            handle.classList.add("is-dragging");

            if (zonaDrop) {
                zonaDrop.classList.add("is-drag-active");
            }

            document.body.classList.add("cotizador-dnd-active");

            ghost = crearGhost(handle, event);
        });

        document.addEventListener("mousemove", function (event) {
            if (!dragActivo) {
                return;
            }

            event.preventDefault();

            moverGhost(event);

            if (cursorSobreZonaDrop(event)) {
                zonaDrop.classList.add("is-drag-over");
            } else {
                zonaDrop.classList.remove("is-drag-over");
            }
        });

        document.addEventListener("mouseup", function (event) {
            if (!dragActivo) {
                return;
            }

            event.preventDefault();

            const soltoEnZona = cursorSobreZonaDrop(event);
            const formId = formIdActivo;

            if (soltoEnZona && formId) {
                enviarFormulario(formId);
                return;
            }

            limpiarDrag();
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && dragActivo) {
                limpiarDrag();
            }
        });
    })();
    /* =========================
    REORDENAR PARTIDAS COTIZADOR
    ========================= */

    (function () {
        const tabla = document.querySelector(".js-cotizador-sortable-table");

        if (!tabla) {
            return;
        }

        const tbody = tabla.querySelector("tbody");
        const reorderUrl = tabla.dataset.reorderUrl;

        if (!tbody || !reorderUrl) {
            return;
        }

        let filaActiva = null;
        let ghost = null;
        let placeholder = null;
        let offsetY = 0;
        let ordenGuardandose = false;

        /* Auto-scroll durante el arrastre */
        let autoScrollFrame = null;
        let ultimoMouseX = 0;
        let ultimoMouseY = 0;

        function crearGhostFila(fila, event) {
            const numero = fila.querySelector(".js-cotizador-partida-numero");
            const descripcion = fila.querySelector(".cotizador-desc-cell strong");

            const textoNumero = numero ? numero.textContent.trim() : "";
            const textoDescripcion = descripcion ? descripcion.textContent.trim() : "Partida de cotización";

            const nuevoGhost = document.createElement("div");
            nuevoGhost.className = "cotizador-row-ghost";
            const icono = document.createElement("i");
            icono.className = "bi bi-grip-vertical";
            const etiqueta = document.createElement("span");
            etiqueta.textContent = `Partida ${textoNumero}`;
            const detalle = document.createElement("strong");
            detalle.textContent = textoDescripcion;
            nuevoGhost.append(icono, etiqueta, detalle);

            document.body.appendChild(nuevoGhost);

            offsetY = 16;

            nuevoGhost.style.left = event.clientX + 14 + "px";
            nuevoGhost.style.top = event.clientY + 14 + "px";

            return nuevoGhost;
        }

        function crearPlaceholderFila(fila) {
            const nuevoPlaceholder = document.createElement("tr");
            nuevoPlaceholder.className = "cotizador-row-placeholder";

            const td = document.createElement("td");
            td.colSpan = fila.children.length;

            // El espacio de destino debe ser pequeño aunque
            // la partida original tenga una descripción muy alta.
            td.style.height = "20px";

            nuevoPlaceholder.appendChild(td);

            return nuevoPlaceholder;
        }

        function moverGhostFila(event) {
            if (!ghost) {
                return;
            }

            ghost.style.left = event.clientX + 14 + "px";
            ghost.style.top = event.clientY + 14 + "px";
        }

        function obtenerFilaDespuesDeCursor(y) {
            const filas = Array.from(
                tbody.querySelectorAll(".js-cotizador-sortable-row:not(.is-row-dragging)")
            );

            let filaCandidata = null;
            let distanciaCandidata = Number.NEGATIVE_INFINITY;

            filas.forEach(function (fila) {
                const rect = fila.getBoundingClientRect();
                const offset = y - rect.top - rect.height / 2;

                if (offset < 0 && offset > distanciaCandidata) {
                    distanciaCandidata = offset;
                    filaCandidata = fila;
                }
            });

            return filaCandidata;
        }
        function actualizarPlaceholderSegunCursor(y) {
            if (!filaActiva || !placeholder) {
                return;
            }

            const filaDespues = obtenerFilaDespuesDeCursor(y);

            if (filaDespues) {
                tbody.insertBefore(
                    placeholder,
                    filaDespues
                );
            } else {
                tbody.appendChild(
                    placeholder
                );
            }
        }


        function detenerAutoScroll() {
            if (autoScrollFrame) {
                cancelAnimationFrame(
                    autoScrollFrame
                );

                autoScrollFrame = null;
            }
        }


        function calcularVelocidadAutoScroll() {
            if (!filaActiva) {
                return 0;
            }

            /*
             * Si tenemos el header sticky, el límite superior
             * empieza justo debajo de él.
             */
            const headerSticky = document.querySelector(
                ".cotizacion-sticky-header"
            );

            const limiteSuperior = headerSticky
                ? headerSticky.getBoundingClientRect().bottom
                : 0;

            const limiteInferior = window.innerHeight;

            /*
             * Área donde comienza a activarse el scroll.
             */
            const zonaScroll = 90;

            /*
             * No queremos auto-scroll si el cursor se fue
             * completamente fuera del área de la tabla.
             */
            const rectTabla = tabla.getBoundingClientRect();

            const dentroHorizontalmente =
                ultimoMouseX >= rectTabla.left - 40 &&
                ultimoMouseX <= rectTabla.right + 40;

            if (!dentroHorizontalmente) {
                return 0;
            }


            /* -----------------------------------------
               SUBIR
            ----------------------------------------- */

            const inicioZonaSuperior =
                limiteSuperior + zonaScroll;

            if (
                ultimoMouseY >= limiteSuperior &&
                ultimoMouseY < inicioZonaSuperior
            ) {
                const proximidad =
                    1 -
                    (
                        (ultimoMouseY - limiteSuperior)
                        / zonaScroll
                    );

                return -Math.max(
                    4,
                    Math.round(18 * proximidad)
                );
            }


            /* -----------------------------------------
               BAJAR
            ----------------------------------------- */

            const inicioZonaInferior =
                limiteInferior - zonaScroll;

            if (
                ultimoMouseY > inicioZonaInferior &&
                ultimoMouseY <= limiteInferior
            ) {
                const proximidad =
                    (
                        ultimoMouseY -
                        inicioZonaInferior
                    ) / zonaScroll;

                return Math.max(
                    4,
                    Math.round(18 * proximidad)
                );
            }


            return 0;
        }


        function ejecutarAutoScroll() {
            detenerAutoScroll();

            function frame() {
                if (
                    !filaActiva ||
                    !ghost ||
                    !placeholder
                ) {
                    autoScrollFrame = null;
                    return;
                }

                const velocidad =
                    calcularVelocidadAutoScroll();

                if (velocidad !== 0) {
                    window.scrollBy({
                        top: velocidad,
                        left: 0,
                        behavior: "auto",
                    });

                    /*
                     * Como la página se movió pero el mouse puede
                     * estar quieto, recalculamos el destino.
                     */
                    actualizarPlaceholderSegunCursor(
                        ultimoMouseY
                    );
                }

                autoScrollFrame =
                    requestAnimationFrame(frame);
            }

            autoScrollFrame =
                requestAnimationFrame(frame);
        }

        function actualizarNumerosVisuales() {
            const filas = tbody.querySelectorAll(".js-cotizador-sortable-row");

            filas.forEach(function (fila, index) {
                const numero = fila.querySelector(".js-cotizador-partida-numero");

                if (numero) {
                    numero.textContent = index + 1;
                }
            });
        }

        function obtenerOrdenActual() {
            return Array.from(
                tbody.querySelectorAll(".js-cotizador-sortable-row")
            ).map(function (fila) {
                return fila.dataset.detalleId;
            });
        }

        async function agruparPartidasPorUnidad() {
            if (ordenGuardandose) {
                return;
            }
            ordenGuardandose = true;
            tabla.classList.add("is-saving-order");
            try {
                const sistemaGuardado = window.SiPRESCotizacionGuardado;
                if (sistemaGuardado && sistemaGuardado.hayCambiosPendientes()) {
                    const guardadoCorrecto = await sistemaGuardado.guardarCambios({
                        recargar: false,
                    });
                    if (!guardadoCorrecto) {
                        throw new Error("Guarda o corrige los cambios pendientes antes de reordenar.");
                    }
                }
                const response = await fetch(reorderUrl, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRFToken": window.SIPRES_COTIZADOR_CSRF || "",
                        "X-Requested-With": "XMLHttpRequest",
                    },
                    body: JSON.stringify({ modo: "agrupar_unidades" }),
                });
                const data = await response.json();
                if (!response.ok || !data.ok || !Array.isArray(data.orden)) {
                    throw new Error(data.message || "No se pudieron reordenar las partidas.");
                }
                const filas = new Map(
                    Array.from(tbody.querySelectorAll(".js-cotizador-sortable-row"))
                        .map(function (fila) { return [String(fila.dataset.detalleId), fila]; })
                );
                data.orden.forEach(function (detalleId) {
                    const fila = filas.get(String(detalleId));
                    if (fila) {
                        tbody.appendChild(fila);
                    }
                });
                actualizarNumerosVisuales();
                window.SiPREsModal.informar({
                    titulo: "Orden guardado",
                    mensaje: data.message,
                    variante: "success",
                });
            } catch (error) {
                window.SiPREsModal.informar({
                    titulo: "No se pudo reordenar",
                    mensaje: error.message || "No se pudieron reordenar las partidas.",
                    variante: "danger",
                });
            } finally {
                ordenGuardandose = false;
                tabla.classList.remove("is-saving-order");
            }
        }

        function limpiarReordenamiento() {
            detenerAutoScroll();

            if (filaActiva) {
                filaActiva.classList.remove("is-row-dragging");
            }

            if (ghost) {
                ghost.remove();
            }

            if (placeholder) {
                placeholder.remove();
            }

            filaActiva = null;
            ghost = null;
            placeholder = null;
            offsetY = 0;

            document.body.classList.remove("cotizador-row-dnd-active");
        }

        async function guardarOrden() {

            if (ordenGuardandose) {
                return;
            }


            const orden =
                obtenerOrdenActual();


            if (!orden.length) {

                limpiarReordenamiento();

                return;
            }


            ordenGuardandose = true;

            tabla.classList.add(
                "is-saving-order"
            );


            try {

                /* =============================================
                   1. GUARDAR CAMBIOS PENDIENTES
                   ============================================= */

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
                            "No se pudo guardar el nuevo orden porque existen cambios pendientes que no pudieron guardarse."
                        );

                    }

                }


                /* =============================================
                   2. GUARDAR NUEVO ORDEN
                   ============================================= */

                const response =
                    await fetch(
                        reorderUrl,
                        {
                            method: "POST",

                            headers: {
                                "Content-Type":
                                    "application/json",

                                "X-CSRFToken":
                                    window.SIPRES_COTIZADOR_CSRF
                                    || "",

                                "X-Requested-With":
                                    "XMLHttpRequest",
                            },

                            body: JSON.stringify({
                                orden: orden,
                            }),
                        }
                    );


                let data = {};


                try {

                    data =
                        await response.json();

                } catch (errorJSON) {

                    throw new Error(
                        "El servidor devolvió una respuesta no válida al guardar el orden."
                    );

                }


                if (
                    !response.ok
                    || !data.ok
                ) {

                    throw new Error(
                        data.message
                        || data.error
                        || "No se pudo guardar el nuevo orden de partidas."
                    );

                }


                /* =============================================
                   3. RECARGAR
                   ============================================= */

                window.location.reload();


            } catch (error) {

                console.error(
                    error
                );


                window.SiPREsModal.informar({
                    titulo: "No se pudo guardar",
                    mensaje: error.message || "No se pudo guardar el nuevo orden de partidas.",
                    variante: "danger",
                });


                /*
                 * Importante:
                 *
                 * Aquí NO recargamos automáticamente.
                 *
                 * Si el problema fue que había algún dato
                 * inválido sin guardar, recargar ocasionaría
                 * que el usuario perdiera lo que escribió.
                 */

            } finally {

                ordenGuardandose = false;

                tabla.classList.remove(
                    "is-saving-order"
                );

            }

        }

        document.addEventListener("mousedown", function (event) {
            const handle = event.target.closest(".js-cotizador-row-drag-handle");

            if (!handle) {
                return;
            }

            const fila = handle.closest(".js-cotizador-sortable-row");

            if (!fila) {
                return;
            }

            event.preventDefault();

            ultimoMouseX = event.clientX;
            ultimoMouseY = event.clientY;

            filaActiva = fila;
            ghost = crearGhostFila(fila, event);
            placeholder = crearPlaceholderFila(fila);

            fila.parentNode.insertBefore(placeholder, fila.nextSibling);
            fila.classList.add("is-row-dragging");

            document.body.classList.add("cotizador-row-dnd-active");
            ejecutarAutoScroll();
        });

        document.addEventListener(
            "mousemove",
            function (event) {
                if (
                    !filaActiva ||
                    !ghost ||
                    !placeholder
                ) {
                    return;
                }

                event.preventDefault();

                ultimoMouseX = event.clientX;
                ultimoMouseY = event.clientY;

                moverGhostFila(event);

                actualizarPlaceholderSegunCursor(
                    event.clientY
                );
            }
        );

        document.addEventListener("mouseup", function (event) {
            if (!filaActiva || !placeholder) {
                return;
            }

            event.preventDefault();
            detenerAutoScroll();

            tbody.insertBefore(filaActiva, placeholder);
            actualizarNumerosVisuales();

            limpiarReordenamiento();
            guardarOrden();
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && filaActiva) {
                window.location.reload();
            }
        });
        const botonAgrupar = document.querySelector(".js-cotizador-agrupar-unidades");
        if (botonAgrupar) {
            botonAgrupar.addEventListener("click", agruparPartidasPorUnidad);
        }
        /* Botones móviles subir/bajar */
        document.querySelectorAll(".js-cotizador-row-move").forEach(function (boton) {
            boton.addEventListener("click", function () {
                if (ordenGuardandose) {
                    return;
                }

                const fila = boton.closest(".js-cotizador-sortable-row");

                if (!fila) {
                    return;
                }

                const direction = boton.dataset.direction;

                if (direction === "up") {
                    const filaAnterior = fila.previousElementSibling;

                    if (filaAnterior && filaAnterior.classList.contains("js-cotizador-sortable-row")) {
                        tbody.insertBefore(fila, filaAnterior);
                        actualizarNumerosVisuales();
                        guardarOrden();
                    }
                }

                if (direction === "down") {
                    const filaSiguiente = fila.nextElementSibling;

                    if (filaSiguiente && filaSiguiente.classList.contains("js-cotizador-sortable-row")) {
                        tbody.insertBefore(filaSiguiente, fila);
                        actualizarNumerosVisuales();
                        guardarOrden();
                    }
                }
            });
        });
    })();
});
