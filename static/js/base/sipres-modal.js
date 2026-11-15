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
            campo: null,
            editor: null,
            descripcion: "",
            detalles: [],
        }, opciones || {});
        const variante = VARIANTES[configuracion.variante] || VARIANTES.info;
        const titulo = elemento.querySelector(".sipres-modal__title");
        const mensaje = elemento.querySelector("[data-sipres-modal-message]");
        const descripcion = elemento.querySelector("[data-sipres-modal-description]");
        const detalles = elemento.querySelector("[data-sipres-modal-details]");
        const icono = elemento.querySelector(".sipres-modal__icon i");
        const cancelar = elemento.querySelector("[data-sipres-modal-cancelar]");
        const confirmar = elemento.querySelector("[data-sipres-modal-confirmar]");
        const campoWrap = elemento.querySelector("[data-sipres-modal-input-wrap]");
        const campoLabel = elemento.querySelector("[data-sipres-modal-input-label]");
        const campoInput = elemento.querySelector("[data-sipres-modal-input]");
        const editorWrap = elemento.querySelector("[data-sipres-modal-editor-wrap]");
        const editorOriginal = elemento.querySelector("[data-sipres-modal-editor-original]");
        const editorInput = elemento.querySelector("[data-sipres-modal-editor]");
        const editorCount = elemento.querySelector("[data-sipres-modal-editor-count]");
        const editorWarnings = elemento.querySelector("[data-sipres-modal-editor-warnings]");
        const editorDescripcionWrap = elemento.querySelector("[data-sipres-modal-editor-description-wrap]");
        const editorDescripcionOriginal = elemento.querySelector("[data-sipres-modal-editor-description-original]");
        const editorDescripcion = elemento.querySelector("[data-sipres-modal-editor-description]");
        const editorFuentesWrap = elemento.querySelector("[data-sipres-modal-editor-sources-wrap]");
        const editorFuentes = elemento.querySelector("[data-sipres-modal-editor-sources]");
        const dialogo = elemento.querySelector(".modal-dialog");
        const modal = window.bootstrap.Modal.getOrCreateInstance(elemento);

        titulo.textContent = configuracion.titulo;
        mensaje.textContent = configuracion.mensaje;
        descripcion.textContent = String(configuracion.descripcion || "");
        descripcion.classList.toggle("d-none", !descripcion.textContent);
        detalles.replaceChildren();
        const listaDetalles = Array.isArray(configuracion.detalles)
            ? configuracion.detalles
            : [];
        listaDetalles.forEach(function (detalle) {
            const item = document.createElement("li");
            item.textContent = String(detalle);
            detalles.appendChild(item);
        });
        detalles.classList.toggle("d-none", listaDetalles.length === 0);
        cancelar.textContent = configuracion.textoCancelar;
        cancelar.classList.toggle("d-none", !configuracion.mostrarCancelar);
        confirmar.textContent = configuracion.textoConfirmar;
        confirmar.disabled = false;
        icono.className = `bi ${configuracion.icono || variante.icono}`;
        elemento.classList.remove(
            "sipres-modal--info", "sipres-modal--warning",
            "sipres-modal--danger", "sipres-modal--success"
        );
        elemento.classList.add(`sipres-modal--${configuracion.variante}`);
        confirmar.className = `sipres-btn ${variante.boton}`;

        const campoConfiguracion = configuracion.campo;
        campoWrap.classList.toggle("d-none", !campoConfiguracion);
        campoInput.classList.remove("is-invalid");
        campoInput.required = Boolean(campoConfiguracion?.requerido);
        campoInput.value = campoConfiguracion?.elemento?.value || "";
        campoLabel.textContent = campoConfiguracion?.etiqueta || "";

        const editorConfiguracion = configuracion.editor;
        editorWrap.classList.toggle("d-none", !editorConfiguracion);
        editorInput.value = editorConfiguracion?.valor || "";
        editorOriginal.textContent = editorConfiguracion?.original || "";
        const tieneDescripcion = editorConfiguracion?.descripcionValor !== undefined;
        editorDescripcionWrap.classList.toggle("d-none", !tieneDescripcion);
        editorDescripcionOriginal.textContent = editorConfiguracion?.descripcionOriginal || "Sin descripción.";
        editorDescripcion.value = editorConfiguracion?.descripcionValor || "";
        dialogo.classList.toggle("modal-lg", Boolean(editorConfiguracion && tieneDescripcion));
        const advertencias = editorConfiguracion?.advertencias || [];
        editorWarnings.classList.toggle("d-none", advertencias.length === 0);
        editorWarnings.textContent = advertencias.length
            ? "Revisión necesaria: " + advertencias.join(", ")
            : "";
        const fuentes = editorConfiguracion?.fuentes || [];
        editorFuentesWrap.classList.toggle("d-none", fuentes.length === 0);
        editorFuentes.replaceChildren();
        fuentes.forEach(function (fuente) {
            if (!String(fuente.url || "").startsWith("https://")) return;
            const item = document.createElement("li");
            const enlace = document.createElement("a");
            enlace.href = fuente.url;
            enlace.target = "_blank";
            enlace.rel = "noopener noreferrer";
            enlace.textContent = fuente.titulo || "Fuente consultada";
            item.appendChild(enlace);
            editorFuentes.appendChild(item);
        });
        const actualizarContador = function () {
            editorCount.textContent = String(editorInput.value.length);
        };
        editorInput.addEventListener("input", actualizarContador);
        actualizarContador();

        return new Promise(function (resolver) {
            let confirmado = false;
            let procesando = false;

            function confirmarAccion() {
                if (procesando) return;
                if (campoConfiguracion?.requerido && !campoInput.value.trim()) {
                    campoInput.classList.add("is-invalid");
                    campoInput.focus();
                    return;
                }
                if (campoConfiguracion?.elemento) {
                    campoConfiguracion.elemento.value = campoInput.value.trim();
                }
                if (editorConfiguracion && !editorInput.value.trim()) {
                    editorInput.classList.add("is-invalid");
                    editorInput.focus();
                    return;
                }
                if (editorConfiguracion && tieneDescripcion && !editorDescripcion.value.trim()) {
                    editorDescripcion.classList.add("is-invalid");
                    editorDescripcion.focus();
                    return;
                }
                procesando = true;
                confirmar.disabled = true;
                confirmado = true;
                modal.hide();
                if (typeof configuracion.onConfirmar === "function") {
                    configuracion.onConfirmar(
                        editorConfiguracion ? editorInput.value.trim() : undefined,
                        editorConfiguracion && tieneDescripcion
                            ? editorDescripcion.value.trim()
                            : undefined
                    );
                }
                resolver(true);
            }

            function cerrar() {
                confirmar.removeEventListener("click", confirmarAccion);
                editorInput.removeEventListener("input", actualizarContador);
                editorInput.classList.remove("is-invalid");
                editorDescripcion.classList.remove("is-invalid");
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

    function editarTexto(opciones) {
        return abrir(Object.assign({
            titulo: "Revisar propuesta",
            mensaje: "La propuesta no se guardará hasta que uses el guardado ordinario.",
            textoConfirmar: "Usar propuesta",
            textoCancelar: "Descartar",
            variante: "info",
        }, opciones || {}));
    }

    function opcionesDesdeDataset(elemento) {
        const formulario = elemento.matches("form") ? elemento : elemento.form;
        const nombreCampo = elemento.dataset.confirmInputName;
        const campoElemento = nombreCampo && formulario
            ? formulario.elements.namedItem(nombreCampo)
            : null;
        return {
            titulo: elemento.dataset.confirmTitle || "Confirmar acción",
            mensaje: elemento.dataset.confirmMessage || "¿Deseas continuar?",
            textoConfirmar: elemento.dataset.confirmButton || "Confirmar",
            textoCancelar: elemento.dataset.cancelButton || "Cancelar",
            variante: elemento.dataset.confirmVariant || "warning",
            campo: campoElemento ? {
                elemento: campoElemento,
                etiqueta: elemento.dataset.confirmInputLabel || "Comentario",
                requerido: elemento.dataset.confirmInputRequired === "true",
            } : null,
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
                formulario.requestSubmit(botonEnvio || undefined);
            },
        }));
    }, true);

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

    window.SiPREsModal = Object.freeze({
        abrir: abrir,
        confirmar: abrir,
        informar: informar,
        editarTexto: editarTexto,
    });
})();
