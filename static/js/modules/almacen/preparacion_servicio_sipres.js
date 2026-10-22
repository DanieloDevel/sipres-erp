document.addEventListener("DOMContentLoaded", function () {
    const pagina = document.querySelector(".preparacion-page[data-enfoque-inicial]");
    const enfoqueInicial = pagina?.dataset.enfoqueInicial || "";

    if (enfoqueInicial) {
        const destino = document.getElementById(enfoqueInicial);
        if (destino) {
            const movimientoReducido = window.matchMedia(
                "(prefers-reduced-motion: reduce)"
            ).matches;
            const obtenerContenedorScroll = function (elemento) {
                let padre = elemento.parentElement;
                while (padre && padre !== document.body) {
                    const estilo = window.getComputedStyle(padre);
                    if (
                        /(auto|scroll)/.test(estilo.overflowY)
                        && padre.scrollHeight > padre.clientHeight
                    ) {
                        return padre;
                    }
                    padre = padre.parentElement;
                }
                return document.scrollingElement || document.documentElement;
            };
            const contenedor = obtenerContenedorScroll(destino);
            const comportamiento = movimientoReducido ? "auto" : "smooth";

            window.requestAnimationFrame(function () {
                if (
                    contenedor === document.scrollingElement
                    || contenedor === document.documentElement
                    || contenedor === document.body
                ) {
                    const posicion = destino.getBoundingClientRect().top + window.scrollY - 16;
                    window.scrollTo({ top: Math.max(posicion, 0), behavior: comportamiento });
                } else {
                    const posicion =
                        destino.getBoundingClientRect().top
                        - contenedor.getBoundingClientRect().top
                        + contenedor.scrollTop
                        - 16;
                    contenedor.scrollTo({ top: Math.max(posicion, 0), behavior: comportamiento });
                }
                destino.focus({ preventScroll: true });
            });

            const url = new URL(window.location.href);
            url.searchParams.delete("enfoque");
            window.history.replaceState({}, "", url.toString());
        }
    }

    document.querySelectorAll("form[data-sipres-confirm='true']").forEach(function (formulario) {
        formulario.addEventListener("submit", function (evento) {
            if (formulario.dataset.sipresConfirmado === "true") {
                return;
            }

            evento.preventDefault();
            const botonEnvio = evento.submitter;

            window.SiPREsModal.confirmar({
                titulo: formulario.dataset.confirmTitle || "Confirmar acción",
                mensaje: formulario.dataset.confirmMessage || "¿Deseas continuar?",
                variante: "warning",
                textoConfirmar: "Confirmar",
                onConfirmar: function () {
                    formulario.dataset.sipresConfirmado = "true";
                    formulario.requestSubmit(botonEnvio || undefined);
                },
            });
        });
    });

    document.querySelectorAll(".evidencia-file-input").forEach(function (input) {
        const salida = document.querySelector(`[data-file-name-for="${input.id}"]`);
        input.addEventListener("change", function () {
            if (salida) {
                salida.textContent = input.files?.[0]?.name || "Sin archivo seleccionado";
            }
        });
    });
});
