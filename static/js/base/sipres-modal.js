(function () {
    "use strict";

    const VARIANTES = {
        info: { icono: "bi-info-circle", boton: "sipres-btn-primary" },
        warning: { icono: "bi-exclamation-triangle", boton: "sipres-btn-primary" },
        danger: { icono: "bi-trash3", boton: "sipres-btn-danger" },
        success: { icono: "bi-check-circle", boton: "sipres-btn-success" },
    };

    function abrir(opciones) {
        const elemento = document.getElementById("sipresCommonModal");
        if (!elemento || !window.bootstrap?.Modal) return Promise.resolve(false);

        const configuracion = Object.assign({
            titulo: "Confirmar acción",
            mensaje: "¿Deseas continuar?",
            textoCancelar: "Cancelar",
            textoConfirmar: "Confirmar",
            variante: "info",
            icono: null,
            onConfirmar: null,
            mostrarCancelar: true,
        }, opciones || {});
        const variante = VARIANTES[configuracion.variante] || VARIANTES.info;
        const titulo = elemento.querySelector(".sipres-modal__title");
        const mensaje = elemento.querySelector("[data-sipres-modal-message]");
        const icono = elemento.querySelector(".sipres-modal__icon i");
        const cancelar = elemento.querySelector("[data-sipres-modal-cancelar]");
        const confirmar = elemento.querySelector("[data-sipres-modal-confirmar]");
        const modal = window.bootstrap.Modal.getOrCreateInstance(elemento);

        titulo.textContent = configuracion.titulo;
        mensaje.textContent = configuracion.mensaje;
        cancelar.textContent = configuracion.textoCancelar;
        cancelar.classList.toggle("d-none", !configuracion.mostrarCancelar);
        confirmar.textContent = configuracion.textoConfirmar;
        icono.className = `bi ${configuracion.icono || variante.icono}`;
        elemento.classList.remove(
            "sipres-modal--info", "sipres-modal--warning",
            "sipres-modal--danger", "sipres-modal--success"
        );
        elemento.classList.add(`sipres-modal--${configuracion.variante}`);
        confirmar.className = `sipres-btn ${variante.boton}`;

        return new Promise(function (resolver) {
            let confirmado = false;

            function confirmarAccion() {
                confirmado = true;
                modal.hide();
                if (typeof configuracion.onConfirmar === "function") {
                    configuracion.onConfirmar();
                }
                resolver(true);
            }

            function cerrar() {
                confirmar.removeEventListener("click", confirmarAccion);
                if (!confirmado) resolver(false);
            }

            confirmar.addEventListener("click", confirmarAccion, { once: true });
            elemento.addEventListener("hidden.bs.modal", cerrar, { once: true });
            modal.show();
        });
    }

    function informar(opciones) {
        return abrir(Object.assign({
            titulo: "Información",
            textoConfirmar: "Aceptar",
            mostrarCancelar: false,
            variante: "info",
        }, opciones || {}));
    }

    function opcionesDesdeDataset(elemento) {
        return {
            titulo: elemento.dataset.confirmTitle || "Confirmar acción",
            mensaje: elemento.dataset.confirmMessage || "¿Deseas continuar?",
            textoConfirmar: elemento.dataset.confirmButton || "Confirmar",
            textoCancelar: elemento.dataset.cancelButton || "Cancelar",
            variante: elemento.dataset.confirmVariant || "warning",
        };
    }

    document.addEventListener("submit", function (evento) {
        const formulario = evento.target.closest("form[data-sipres-confirm='true']");
        if (!formulario || formulario.dataset.sipresConfirmado === "true") return;

        evento.preventDefault();
        evento.stopImmediatePropagation();
        const botonEnvio = evento.submitter;
        abrir(Object.assign(opcionesDesdeDataset(formulario), {
            onConfirmar: function () {
                formulario.dataset.sipresConfirmado = "true";
                if (formulario.dataset.sipresLoaderTitle) {
                    window.SiPREsLoader?.show(
                        formulario.dataset.sipresLoaderTitle,
                        formulario.dataset.sipresLoaderMessage || ""
                    );
                    if (botonEnvio) botonEnvio.disabled = true;
                }
                formulario.requestSubmit(botonEnvio || undefined);
            },
        }));
    });

    document.addEventListener("click", function (evento) {
        const control = evento.target.closest("[data-sipres-confirm-action='true']");
        if (!control || control.dataset.sipresConfirmado === "true") return;

        evento.preventDefault();
        evento.stopImmediatePropagation();
        abrir(Object.assign(opcionesDesdeDataset(control), {
            onConfirmar: function () {
                if (control.matches("a[href]")) {
                    window.location.assign(control.href);
                    return;
                }
                if (control.form) {
                    if (control.form.matches("[data-sipres-confirm='true']")) {
                        control.form.dataset.sipresConfirmado = "true";
                    }
                    control.form.requestSubmit(control);
                    return;
                }
                control.dataset.sipresConfirmado = "true";
                control.click();
                delete control.dataset.sipresConfirmado;
            },
        }));
    });

    window.SiPREsModal = Object.freeze({ abrir: abrir, confirmar: abrir, informar: informar });
})();
