(function () {
    "use strict";

    const RETRASO_PREDETERMINADO = 250;
    const loader = document.getElementById("sipresGlobalLoader");
    const loaderTitle = document.getElementById("sipresLoaderTitle");
    const loaderText = document.getElementById("sipresLoaderText");
    const operaciones = new Map();
    let secuencia = 0;
    let temporizador = null;

    function actualizarContenido(operacion) {
        if (loaderTitle) loaderTitle.textContent = operacion.title;
        if (loaderText) loaderText.textContent = operacion.text;
    }

    function mostrarOverlay(operacion) {
        if (!loader || !operaciones.has(operacion.token)) return;
        actualizarContenido(operacion);
        loader.classList.remove("d-none");
        loader.setAttribute("aria-hidden", "false");
        document.body.setAttribute("aria-busy", "true");
    }

    function ocultarOverlay() {
        if (temporizador) {
            window.clearTimeout(temporizador);
            temporizador = null;
        }
        if (loader) {
            loader.classList.add("d-none");
            loader.setAttribute("aria-hidden", "true");
        }
        document.body.removeAttribute("aria-busy");
    }

    function showLoader(title = "Procesando...", text = "Espere un momento por favor.", options = {}) {
        const token = `sipres-loader-${++secuencia}`;
        const operacion = {
            token,
            title,
            text,
            delay: Number.isFinite(options.delay)
                ? Math.max(0, options.delay)
                : RETRASO_PREDETERMINADO,
        };
        operaciones.set(token, operacion);

        if (temporizador) window.clearTimeout(temporizador);
        if (operacion.delay === 0) mostrarOverlay(operacion);
        else {
            temporizador = window.setTimeout(function () {
                temporizador = null;
                mostrarOverlay(operacion);
            }, operacion.delay);
        }
        return token;
    }

    function hideLoader(token) {
        if (token) operaciones.delete(token);
        else operaciones.clear();

        if (!operaciones.size) {
            ocultarOverlay();
            return;
        }
        mostrarOverlay(Array.from(operaciones.values()).at(-1));
    }

    function resetLoader() {
        operaciones.clear();
        ocultarOverlay();
        document.querySelectorAll("[data-sipres-loader-disabled='true']").forEach(function (control) {
            control.disabled = false;
            control.classList.remove("disabled");
            delete control.dataset.sipresLoaderDisabled;
        });
        document.querySelectorAll("form[data-sipres-submitting='true']").forEach(function (formulario) {
            delete formulario.dataset.sipresSubmitting;
            delete formulario.dataset.sipresConfirmado;
        });
    }

    window.SiPREsLoader = Object.freeze({
        show: showLoader,
        hide: hideLoader,
        reset: resetLoader,
    });

    document.addEventListener("submit", function (evento) {
        const formulario = evento.target.closest(
            "form[data-loader='true'], form[data-sipres-loader-title]"
        );
        if (!formulario || evento.defaultPrevented || !formulario.checkValidity()) return;

        if (formulario.dataset.sipresSubmitting === "true") {
            evento.preventDefault();
            evento.stopImmediatePropagation();
            return;
        }

        formulario.dataset.sipresSubmitting = "true";
        const title = formulario.dataset.loaderTitle
            || formulario.dataset.sipresLoaderTitle
            || "Procesando...";
        const text = formulario.dataset.loaderText
            || formulario.dataset.sipresLoaderMessage
            || "Espere un momento por favor.";
        showLoader(title, text);

        // Se difiere el disabled para que el name/value del submitter forme parte
        // del POST. El marcador anterior ya bloquea un segundo submit.
        window.setTimeout(function () {
            formulario.querySelectorAll("button[type='submit'], input[type='submit']").forEach(function (button) {
                button.disabled = true;
                button.classList.add("disabled");
                button.dataset.sipresLoaderDisabled = "true";
            });
        }, 0);
    });

    document.querySelectorAll("a[data-loader-link='true']").forEach(function (link) {
        link.addEventListener("click", function () {
            showLoader(
                link.dataset.loaderTitle || "Cargando...",
                link.dataset.loaderText || "Espere un momento por favor."
            );
        });
    });

    window.addEventListener("pageshow", resetLoader);
})();
