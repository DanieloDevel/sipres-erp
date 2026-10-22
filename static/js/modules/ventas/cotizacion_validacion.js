(() => {
    "use strict";

    document.addEventListener("DOMContentLoaded", () => {
        const botonValidar = document.querySelector(".js-cotizacion-validar");
        const modalElemento = document.getElementById(
            "modalValidacionCotizacion"
        );

        if (!botonValidar || !modalElemento) {
            return;
        }

        if (typeof bootstrap === "undefined") {
            console.error(
                "Bootstrap no está disponible para abrir el modal de validación."
            );
            return;
        }

        const modal = bootstrap.Modal.getOrCreateInstance(modalElemento);

        const botonValidarNuevamente = document.getElementById(
            "btnValidarCotizacionNuevamente"
        );

        const loading = document.getElementById(
            "cotizacionValidacionLoading"
        );

        const errorContenedor = document.getElementById(
            "cotizacionValidacionError"
        );

        const contenido = document.getElementById(
            "cotizacionValidacionContenido"
        );

        const resumenContenedor = document.getElementById(
            "cotizacionValidacionResumen"
        );

        const estadoContenedor = document.getElementById(
            "cotizacionValidacionEstado"
        );

        const erroresContenedor = document.getElementById(
            "cotizacionValidacionErrores"
        );

        const advertenciasContenedor = document.getElementById(
            "cotizacionValidacionAdvertencias"
        );

        const duplicadosContenedor = document.getElementById(
            "cotizacionValidacionDuplicados"
        );

        let validando = false;

        async function leerRespuestaJSON(respuesta) {
            if (respuesta.redirected || respuesta.status === 401) {
                throw new Error(
                    "Tu sesión expiró. Inicia sesión nuevamente y vuelve a intentarlo."
                );
            }

            const tipo = respuesta.headers.get("content-type") || "";
            if (!tipo.includes("application/json")) {
                if (respuesta.status === 403) {
                    throw new Error(
                        "La solicitud fue rechazada por la protección CSRF. " +
                        "Recarga la página antes de volver a intentarlo."
                    );
                }
                throw new Error(
                    `El servidor devolvió una respuesta inesperada (HTTP ${respuesta.status}).`
                );
            }

            let datos;
            try {
                datos = await respuesta.json();
            } catch (errorJSON) {
                throw new Error("El servidor devolvió un JSON inválido.");
            }

            if (!respuesta.ok || !datos.ok) {
                throw new Error(
                    datos.error || `No se pudo completar la operación (HTTP ${respuesta.status}).`
                );
            }
            return datos;
        }


        function obtenerCookie(nombre) {
            if (window.SIPRES_COTIZADOR_CSRF) {
                return window.SIPRES_COTIZADOR_CSRF;
            }
            const cookies = document.cookie
                ? document.cookie.split(";")
                : [];

            for (const cookieActual of cookies) {
                const cookie = cookieActual.trim();

                if (cookie.startsWith(`${nombre}=`)) {
                    return decodeURIComponent(
                        cookie.substring(nombre.length + 1)
                    );
                }
            }

            return "";
        }


        function escaparHTML(valor) {
            return String(valor ?? "")
                .replaceAll("&", "&amp;")
                .replaceAll("<", "&lt;")
                .replaceAll(">", "&gt;")
                .replaceAll('"', "&quot;")
                .replaceAll("'", "&#039;");
        }


        function mostrarCarga() {
            loading.classList.remove("d-none");
            errorContenedor.classList.add("d-none");
            contenido.classList.add("d-none");

            botonValidar.classList.add("is-validating");
            botonValidar.disabled = true;

            if (botonValidarNuevamente) {
                botonValidarNuevamente.disabled = true;
            }
        }


        function ocultarCarga() {
            loading.classList.add("d-none");

            botonValidar.classList.remove("is-validating");
            botonValidar.disabled = false;

            if (botonValidarNuevamente) {
                botonValidarNuevamente.disabled = false;
            }
        }


        function mostrarError(mensaje) {
            errorContenedor.innerHTML = `
                <i class="bi bi-exclamation-octagon"></i>
                <strong>No se pudo validar la cotización</strong>
                <span>${escaparHTML(mensaje)}</span>
            `;

            errorContenedor.classList.remove("d-none");
            contenido.classList.add("d-none");
        }


        function construirStat(etiqueta, valor, clase = "") {
            return `
                <div class="cotizador-validacion-stat ${clase}">
                    <span>${escaparHTML(etiqueta)}</span>
                    <strong>${escaparHTML(valor)}</strong>
                </div>
            `;
        }


        function obtenerPrimerDetalle(incidencia) {
            if (incidencia.detalle_id) {
                return incidencia.detalle_id;
            }

            if (
                Array.isArray(incidencia.detalle_ids) &&
                incidencia.detalle_ids.length
            ) {
                return incidencia.detalle_ids[0];
            }

            return null;
        }


        function construirIncidencia(incidencia, tipo) {
            const detalleId = obtenerPrimerDetalle(incidencia);

            let icono = "bi-exclamation-circle";
            let clase = "is-warning";

            if (tipo === "error") {
                icono = "bi-x-circle-fill";
                clase = "is-error";
            }

            const referencia = incidencia.partida
                ? `Partida ${incidencia.partida}`
                : incidencia.partidas?.length
                    ? `Partidas ${incidencia.partidas.join(", ")}`
                    : incidencia.codigo;

            const botonIr = detalleId
                ? `
                    <button type="button"
                            class="btn btn-sm btn-outline-secondary
                                   cotizador-validacion-ir
                                   js-validacion-ir-partida"
                            data-detalle-id="${detalleId}">
                        <i class="bi bi-arrow-down-right"></i>
                        Ir a partida
                    </button>
                `
                : "";

            return `
                <div class="cotizador-validacion-item ${clase}">
                    <div class="cotizador-validacion-item-main">
                        <i class="bi ${icono}"></i>

                        <div>
                            <p>${escaparHTML(incidencia.mensaje)}</p>
                            <small>${escaparHTML(referencia)}</small>
                        </div>
                    </div>

                    ${botonIr}
                </div>
            `;
        }


        function construirSeccion(
            titulo,
            icono,
            elementos,
            tipo
        ) {
            if (!Array.isArray(elementos) || !elementos.length) {
                return "";
            }

            const contenidoItems = elementos
                .map((elemento) => construirIncidencia(elemento, tipo))
                .join("");

            return `
                <section class="cotizador-validacion-section">
                    <div class="cotizador-validacion-section-header">
                        <i class="bi ${icono}"></i>
                        <h6>${escaparHTML(titulo)}</h6>
                        <span>${elementos.length}</span>
                    </div>

                    <div class="cotizador-validacion-list">
                        ${contenidoItems}
                    </div>
                </section>
            `;
        }


        function construirDuplicado(duplicado) {
            const aceptado = Boolean(duplicado.aceptado);

            const clase = aceptado
                ? "is-accepted"
                : "is-duplicate";

            const icono = aceptado
                ? "bi-check-circle-fill"
                : "bi-copy";

            const detalleIds = Array.isArray(
                duplicado.detalle_ids
            )
                ? duplicado.detalle_ids
                : [];

            const partidas = Array.isArray(
                duplicado.partidas
            )
                ? duplicado.partidas
                : [];

            const firma = escaparHTML(
                duplicado.firma || ""
            );

            const resolverId =
                `resolverDuplicado_${firma.replace(
                    /[^a-zA-Z0-9]/g,
                    ""
                )}`;

            let acciones = "";

            if (aceptado) {
                acciones = `
                    <div class="cotizador-validacion-duplicado-estado">
                        <i class="bi bi-check2-circle"></i>
                        Revisado y aceptado
                    </div>
                `;
            } else {
                const botonesEliminar = detalleIds
                    .map((detalleId, indice) => {
                        const partida =
                            partidas[indice] ?? "?";

                        return `
                            <button type="button"
                                    class="btn btn-sm btn-outline-danger
                                        js-duplicado-eliminar"
                                    data-firma="${firma}"
                                    data-detalle-id="${detalleId}">
                                <i class="bi bi-trash3"></i>
                                Eliminar partida
                                ${escaparHTML(partida)}
                            </button>
                        `;
                    })
                    .join("");

                acciones = `
                    <div class="cotizador-validacion-duplicado-actions">

                        <button type="button"
                                class="btn btn-sm btn-outline-success
                                    js-duplicado-aceptar"
                                data-firma="${firma}">
                            <i class="bi bi-check2-circle"></i>
                            Mantener ambas
                        </button>

                        <button type="button"
                                class="btn btn-sm btn-outline-danger
                                    js-duplicado-resolver"
                                data-resolver-id="${resolverId}">
                            <i class="bi bi-trash3"></i>
                            Resolver duplicado
                        </button>

                    </div>

                    <div id="${resolverId}"
                        class="cotizador-validacion-resolver d-none">

                        <div class="cotizador-validacion-resolver-titulo">
                            <i class="bi bi-exclamation-triangle"></i>

                            <span>
                                ¿Qué partida deseas eliminar?
                            </span>
                        </div>

                        <div class="cotizador-validacion-resolver-botones">
                            ${botonesEliminar}
                        </div>

                        <small>
                            La partida seleccionada se eliminará y
                            SiPREs renumerará automáticamente las restantes.
                        </small>

                    </div>
                `;
            }

            return `
                <div class="cotizador-validacion-item ${clase}">

                    <div class="cotizador-validacion-duplicado-contenido">

                        <div class="cotizador-validacion-item-main">
                            <i class="bi ${icono}"></i>

                            <div>
                                <p>
                                    <strong>
                                        ${escaparHTML(duplicado.nombre)}
                                    </strong>
                                </p>

                                <small>
                                    Partidas:
                                    ${escaparHTML(
                partidas.join(", ")
            )}
                                </small>
                            </div>
                        </div>

                        ${acciones}

                    </div>

                </div>
            `;
        }


        function renderizarResultado(resultado) {
            const resumen = resultado.resumen || {};

            resumenContenedor.innerHTML = [
                construirStat(
                    "Partidas",
                    resumen.partidas || 0
                ),
                construirStat(
                    "Errores",
                    resumen.errores || 0,
                    resumen.errores ? "is-error" : "is-success"
                ),
                construirStat(
                    "Advertencias",
                    resumen.advertencias || 0,
                    resumen.advertencias ? "is-warning" : "is-success"
                ),
                construirStat(
                    "Duplicados pendientes",
                    resumen.duplicados_pendientes || 0,
                    resumen.duplicados_pendientes
                        ? "is-error"
                        : "is-success"
                ),
            ].join("");

            if (resultado.puede_validar) {
                estadoContenedor.innerHTML = `
                    <div class="cotizador-validacion-success">
                        <i class="bi bi-check-circle-fill"></i>
                        <strong>Cotización validada correctamente</strong>
                        <span>
                            No existen errores bloqueantes ni duplicados
                            pendientes de decisión.
                        </span>
                    </div>
                `;
            } else {
                estadoContenedor.innerHTML = "";
            }

            erroresContenedor.innerHTML = construirSeccion(
                "Errores que impiden validar",
                "bi-x-octagon-fill text-danger",
                resultado.errores || [],
                "error"
            );

            advertenciasContenedor.innerHTML = construirSeccion(
                "Advertencias para revisión",
                "bi-exclamation-triangle-fill text-warning",
                resultado.advertencias || [],
                "warning"
            );

            const duplicados = resultado.duplicados || [];

            if (duplicados.length) {
                duplicadosContenedor.innerHTML = `
                    <section class="cotizador-validacion-section">
                        <div class="cotizador-validacion-section-header">
                            <i class="bi bi-copy text-primary"></i>
                            <h6>Posibles partidas duplicadas</h6>
                            <span>${duplicados.length}</span>
                        </div>

                        <div class="cotizador-validacion-list">
                            ${duplicados
                        .map(construirDuplicado)
                        .join("")}
                        </div>
                    </section>
                `;
            } else {
                duplicadosContenedor.innerHTML = "";
            }

            errorContenedor.classList.add("d-none");
            contenido.classList.remove("d-none");

            registrarBotonesIrPartida();
        }


        function actualizarBoton(validada, resumen) {
            const icono = botonValidar.querySelector(
                ".js-cotizacion-validar-icono"
            );

            const texto = botonValidar.querySelector(
                ".js-cotizacion-validar-texto"
            );

            const contador = botonValidar.querySelector(
                ".js-cotizacion-validar-count"
            );

            const pendientes =
                Number(resumen?.errores || 0) +
                Number(resumen?.duplicados_pendientes || 0);

            botonValidar.classList.remove(
                "btn-outline-dark",
                "btn-outline-danger",
                "btn-outline-success"
            );

            if (validada) {
                botonValidar.classList.add("btn-outline-success");

                if (icono) {
                    icono.className =
                        "bi bi-check-circle-fill " +
                        "js-cotizacion-validar-icono";
                }

                if (texto) {
                    texto.textContent = "Validada";
                }

                contador?.classList.add("d-none");
            } else {
                botonValidar.classList.add(
                    pendientes
                        ? "btn-outline-danger"
                        : "btn-outline-dark"
                );

                if (icono) {
                    icono.className =
                        "bi bi-clipboard-check " +
                        "js-cotizacion-validar-icono";
                }

                if (texto) {
                    texto.textContent = pendientes
                        ? "Revisar"
                        : "Validar";
                }

                if (contador) {
                    contador.textContent = String(pendientes);
                    contador.classList.toggle(
                        "d-none",
                        pendientes === 0
                    );
                }
            }

            botonValidar.dataset.validada = validada
                ? "true"
                : "false";
        }


        function registrarBotonesIrPartida() {
            modalElemento
                .querySelectorAll(".js-validacion-ir-partida")
                .forEach((boton) => {
                    boton.addEventListener("click", () => {
                        const detalleId =
                            boton.dataset.detalleId;

                        const fila = document.querySelector(
                            `.js-cotizador-cliente-row` +
                            `[data-detalle-id="${detalleId}"]`
                        );

                        if (!fila) {
                            return;
                        }

                        modal.hide();

                        window.setTimeout(() => {
                            fila.scrollIntoView({
                                behavior: "smooth",
                                block: "center",
                            });

                            fila.classList.add(
                                "cotizador-validacion-highlight"
                            );

                            window.setTimeout(() => {
                                fila.classList.remove(
                                    "cotizador-validacion-highlight"
                                );
                            }, 2400);
                        }, 280);
                    });
                });
        }

        async function ejecutarAccionDuplicado(
            url,
            datosPost,
            recargarPagina = false
        ) {
            if (validando) {
                return;
            }

            validando = true;
            mostrarCarga();

            try {
                const cuerpo = new URLSearchParams();

                Object.entries(datosPost).forEach(
                    ([clave, valor]) => {
                        cuerpo.append(
                            clave,
                            String(valor)
                        );
                    }
                );

                const respuesta = await fetch(
                    url,
                    {
                        method: "POST",
                        credentials: "same-origin",

                        headers: {
                            "X-CSRFToken":
                                obtenerCookie("csrftoken"),

                            "X-Requested-With":
                                "XMLHttpRequest",

                            "Accept":
                                "application/json",

                            "Content-Type":
                                "application/x-www-form-urlencoded;charset=UTF-8",
                        },

                        body: cuerpo.toString(),
                    }
                );

                const datos = await leerRespuestaJSON(respuesta);

                if (recargarPagina) {
                    window.location.reload();
                    return;
                }

                renderizarResultado(
                    datos.resultado
                );

                actualizarBoton(
                    datos.validada,
                    datos.resultado.resumen
                );

            } catch (error) {
                console.error(error);

                mostrarError(
                    error.message ||
                    "Ocurrió un error al resolver el duplicado."
                );

            } finally {
                validando = false;
                ocultarCarga();
            }
        }


        async function ejecutarValidacion() {
            if (validando) {
                return;
            }

            validando = true;
            mostrarCarga();
            modal.show();

            try {

                /* =============================================
                   GUARDAR CAMBIOS PENDIENTES ANTES DE VALIDAR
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

                        mostrarError(
                            "No se validó la cotización porque " +
                            "existen cambios que no pudieron guardarse."
                        );

                        return;
                    }

                }


                /* =============================================
                   VALIDAR COTIZACIÓN
                ============================================= */

                const respuesta = await fetch(
                    botonValidar.dataset.validarUrl,
                    {
                        method: "POST",
                        credentials: "same-origin",

                        headers: {
                            "X-CSRFToken":
                                obtenerCookie("csrftoken"),

                            "X-Requested-With":
                                "XMLHttpRequest",

                            "Accept":
                                "application/json",
                        },
                    }
                );


                const datos = await leerRespuestaJSON(respuesta);


                renderizarResultado(
                    datos.resultado
                );


                actualizarBoton(
                    datos.validada,
                    datos.resultado.resumen
                );


            } catch (error) {

                console.error(
                    error
                );


                mostrarError(
                    error.message
                    || "Ocurrió un error inesperado."
                );


            } finally {

                validando = false;

                ocultarCarga();

            }
        }

        modalElemento.addEventListener(
            "click",
            async (evento) => {

                /* =============================================
                   MOSTRAR OPCIONES PARA ELIMINAR
                ============================================= */

                const botonResolver =
                    evento.target.closest(
                        ".js-duplicado-resolver"
                    );

                if (botonResolver) {
                    const resolverId =
                        botonResolver.dataset.resolverId;

                    const contenedorResolver =
                        document.getElementById(
                            resolverId
                        );

                    if (contenedorResolver) {
                        contenedorResolver.classList.toggle(
                            "d-none"
                        );
                    }

                    return;
                }


                /* =============================================
                   MANTENER DUPLICADOS
                ============================================= */

                const botonAceptar =
                    evento.target.closest(
                        ".js-duplicado-aceptar"
                    );

                if (botonAceptar) {
                    const firma =
                        botonAceptar.dataset.firma;

                    if (!firma) {
                        return;
                    }

                    const confirmar = await window.SiPREsModal.confirmar({
                        titulo: "Conservar partidas",
                        mensaje: "¿Confirmas que estas partidas son correctas y deseas conservarlas ambas?",
                        variante: "warning",
                    });

                    if (!confirmar) {
                        return;
                    }

                    await ejecutarAccionDuplicado(
                        botonValidar.dataset
                            .duplicadoAceptarUrl,
                        {
                            firma: firma,
                        }
                    );

                    return;
                }


                /* =============================================
                   ELIMINAR PARTIDA DUPLICADA
                ============================================= */

                const botonEliminar =
                    evento.target.closest(
                        ".js-duplicado-eliminar"
                    );

                if (botonEliminar) {
                    const firma =
                        botonEliminar.dataset.firma;

                    const detalleId =
                        botonEliminar.dataset.detalleId;

                    if (!firma || !detalleId) {
                        return;
                    }

                    const textoBoton =
                        botonEliminar.textContent
                            .trim()
                            .replace(/\s+/g, " ");

                    const confirmar = await window.SiPREsModal.confirmar({
                        titulo: "Eliminar partida",
                        mensaje: `¿Confirmas ${textoBoton.toLowerCase()}? Esta acción eliminará la partida de la cotización.`,
                        variante: "danger",
                        textoConfirmar: "Eliminar",
                    });

                    if (!confirmar) {
                        return;
                    }

                    await ejecutarAccionDuplicado(
                        botonValidar.dataset
                            .duplicadoEliminarUrl,
                        {
                            firma: firma,
                            detalle_id: detalleId,
                        },
                        true
                    );
                }
            }
        );


        botonValidar.addEventListener(
            "click",
            ejecutarValidacion
        );

        botonValidarNuevamente?.addEventListener(
            "click",
            ejecutarValidacion
        );
    });
})();
