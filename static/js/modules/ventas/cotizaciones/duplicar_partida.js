document.addEventListener("DOMContentLoaded", function () {

    function getCookie(name) {
        if (window.SIPRES_COTIZADOR_CSRF) {
            return window.SIPRES_COTIZADOR_CSRF;
        }
        let cookieValue = null;

        if (document.cookie && document.cookie !== "") {
            const cookies = document.cookie.split(";");

            for (let cookie of cookies) {
                cookie = cookie.trim();

                if (cookie.startsWith(name + "=")) {
                    cookieValue = decodeURIComponent(
                        cookie.substring(name.length + 1)
                    );

                    break;
                }
            }
        }

        return cookieValue;
    }


    // =====================================================
    // DUPLICAR
    // =====================================================

    document.addEventListener(
        "click",
        async function (event) {

            const boton = event.target.closest(
                ".js-cotizacion-detalle-duplicar"
            );

            if (!boton) {
                return;
            }

            event.preventDefault();

            const url = boton.dataset.duplicarUrl;

            if (!url) {
                return;
            }

            const htmlOriginal = boton.innerHTML;

            boton.disabled = true;

            boton.innerHTML = `
                <span class="spinner-border spinner-border-sm"
                      role="status">
                </span>
            `;

            try {

                /* =================================================
                   GUARDAR CAMBIOS PENDIENTES ANTES DE DUPLICAR
                   ================================================= */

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
                            "No se duplicó la partida porque existen cambios que no pudieron guardarse."
                        );

                    }

                }


                /* =================================================
                   DUPLICAR
                   ================================================= */

                const response = await fetch(
                    url,
                    {
                        method: "POST",

                        headers: {
                            "X-CSRFToken": getCookie(
                                "csrftoken"
                            ),
                            "X-Requested-With": "XMLHttpRequest",
                        },
                    }
                );

                const data = await response.json();

                if (!response.ok || !data.ok) {
                    throw new Error(
                        data.error
                        || "No se pudo duplicar la partida."
                    );
                }

                // -----------------------------------------
                // Recargar indicando cuál fue la copia.
                // -----------------------------------------

                const currentUrl = new URL(
                    window.location.href
                );

                currentUrl.searchParams.set(
                    "duplicado",
                    data.detalle_id
                );

                window.location.href = (
                    currentUrl.toString()
                );

            } catch (error) {
                console.error(error);

                window.SiPREsModal.informar({
                    titulo: "No se pudo duplicar",
                    mensaje: error.message || "No se pudo duplicar la partida.",
                    variante: "danger",
                });

                boton.disabled = false;
                boton.innerHTML = htmlOriginal;
            }
        }
    );


    // =====================================================
    // LOCALIZAR LA PARTIDA DUPLICADA DESPUÉS DE RECARGAR
    // =====================================================

    const parametros = new URLSearchParams(
        window.location.search
    );

    const detalleDuplicado = parametros.get(
        "duplicado"
    );

    if (!detalleDuplicado) {
        return;
    }

    const fila = document.querySelector(
        `.js-cotizador-sortable-row[data-detalle-id="${detalleDuplicado}"]`
    );

    if (!fila) {
        return;
    }

    const nombreDuplicado = fila.querySelector('input[name="nombre_concepto"]');
    const descripcionDuplicada = fila.querySelector('textarea[name="descripcion"]');
    const urlMejora = fila.dataset.mejorarTituloUrl;

    if (nombreDuplicado && descripcionDuplicada && urlMejora) {
        const botonMejora = document.createElement("button");
        botonMejora.type = "button";
        botonMejora.className = "btn btn-sm btn-outline-primary mt-2 js-mejorar-titulo-duplicado";
        botonMejora.innerHTML = '<i class="bi bi-stars"></i> Mejorar texto';
        nombreDuplicado.insertAdjacentElement("afterend", botonMejora);

        botonMejora.addEventListener("click", async function () {
            if (botonMejora.disabled) return;
            const tituloActual = nombreDuplicado.value.trim();
            if (!tituloActual) {
                window.SiPREsModal.informar({
                    titulo: "Título requerido",
                    mensaje: "Escribe un título antes de solicitar una mejora.",
                    variante: "warning",
                });
                return;
            }
            const contenidoOriginal = botonMejora.innerHTML;
            botonMejora.disabled = true;
            botonMejora.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Mejorando';
            try {
                const response = await fetch(urlMejora, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRFToken": getCookie("csrftoken"),
                        "X-Requested-With": "XMLHttpRequest",
                    },
                    body: JSON.stringify({
                        titulo: tituloActual,
                        descripcion: descripcionDuplicada.value.trim(),
                    }),
                });
                const data = await response.json();
                if (!response.ok || !data.ok) {
                    throw new Error(data.error || "No se pudo generar una propuesta.");
                }
                window.SiPREsModal.editarTexto({
                    titulo: "Mejorar texto",
                    mensaje: data.aviso,
                    editor: {
                        original: data.original,
                        valor: data.propuesta,
                        descripcionOriginal: data.descripcion_original,
                        descripcionValor: data.descripcion_propuesta,
                        advertencias: (data.omisiones || []).concat(data.advertencias || []),
                        fuentes: data.fuentes || [],
                    },
                    onConfirmar: function (propuesta, descripcionPropuesta) {
                        nombreDuplicado.value = propuesta;
                        descripcionDuplicada.value = descripcionPropuesta;
                        nombreDuplicado.dispatchEvent(new Event("input", { bubbles: true }));
                        descripcionDuplicada.dispatchEvent(new Event("input", { bubbles: true }));
                        nombreDuplicado.focus();
                    },
                });
            } catch (error) {
                window.SiPREsModal.informar({
                    titulo: "No se pudo mejorar el texto",
                    mensaje: error.message || "Gemini no está disponible.",
                    variante: "danger",
                });
            } finally {
                botonMejora.disabled = false;
                botonMejora.innerHTML = contenidoOriginal;
            }
        });
    }

    // Dar oportunidad al navegador de terminar layout.
    setTimeout(
        function () {

            fila.scrollIntoView(
                {
                    behavior: "smooth",
                    block: "center",
                }
            );

            fila.classList.add(
                "cotizador-row-duplicated"
            );

            const nombre = nombreDuplicado;

            if (nombre) {
                setTimeout(
                    function () {
                        nombre.focus();
                        nombre.select();
                    },
                    450
                );
            }

            setTimeout(
                function () {
                    fila.classList.remove(
                        "cotizador-row-duplicated"
                    );
                },
                2500
            );

        },
        150
    );


    // =====================================================
    // QUITAR ?duplicado=... DE LA URL
    // =====================================================

    const cleanUrl = new URL(
        window.location.href
    );

    cleanUrl.searchParams.delete(
        "duplicado"
    );

    window.history.replaceState(
        {},
        "",
        cleanUrl.toString()
    );
});
