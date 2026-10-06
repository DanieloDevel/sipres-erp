document.addEventListener("DOMContentLoaded", function () {

    function getCookie(name) {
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

            const nombre = fila.querySelector(
                'input[name="nombre_concepto"]'
            );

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
