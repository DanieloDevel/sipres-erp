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

    window.SiPREsModal = Object.freeze({ abrir: abrir, confirmar: abrir });
})();
