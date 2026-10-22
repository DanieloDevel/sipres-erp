document.addEventListener("DOMContentLoaded", function () {
    "use strict";

    const form = document.getElementById("formDevolucion");
    if (!form || form.dataset.capturaCompuestaInicializada === "1") return;
    form.dataset.capturaCompuestaInicializada = "1";

    const numero = function (valor) {
        const resultado = Number.parseFloat(valor || "0");
        return Number.isFinite(resultado) ? resultado : 0;
    };
    const redondear = function (valor) {
        return Math.round((valor + Number.EPSILON) * 100) / 100;
    };
    const destinos = Array.from(form.querySelectorAll(".devolucion-destinos"));
    const botonFinal = document.getElementById("btnConfirmarDevolucion");
    const fotoGeneral = document.getElementById("fotoGeneral");
    const previewGeneral = document.getElementById("previewGeneral");
    const evidenciaGeneralCompleta = form.dataset.evidenciaGeneralCompleta === "true";

    const actualizarDestino = function (contenedor) {
        const pendienteInicial = numero(contenedor.dataset.pendiente);
        const conciliadoPrevio = numero(contenedor.querySelector(".js-conciliado-previo")?.textContent);
        let nuevaCaptura = 0;

        contenedor.querySelectorAll(".devolucion-destino").forEach(function (fila) {
            const cantidad = fila.querySelector(".devolucion-cantidad-destino");
            const valor = numero(cantidad?.value);
            const activa = valor > 0;
            nuevaCaptura += valor;
            const observacion = fila.querySelector(".devolucion-observacion-destino");
            const foto = fila.querySelector(".devolucion-foto-destino");
            const confirmacion = fila.querySelector(".devolucion-confirmacion-perdida");
            if (observacion) observacion.required = activa;
            if (foto) foto.required = activa;
            if (confirmacion) confirmacion.required = activa;
            fila.classList.toggle("is-active", activa);
        });

        nuevaCaptura = redondear(nuevaCaptura);
        const restante = redondear(pendienteInicial - nuevaCaptura);
        contenedor.querySelector(".js-nueva-captura").textContent = nuevaCaptura.toFixed(2);
        contenedor.querySelector(".js-total-conciliado").textContent = redondear(conciliadoPrevio + nuevaCaptura).toFixed(2);
        contenedor.querySelector(".js-pendiente").textContent = Math.max(0, restante).toFixed(2);
        const error = contenedor.querySelector(".js-error-cantidades");
        const excede = restante < -0.001;
        error.classList.toggle("d-none", !excede);
        error.textContent = excede
            ? `La nueva captura excede el pendiente por ${Math.abs(restante).toFixed(2)}.`
            : "";
        return {nuevaCaptura: nuevaCaptura, restante: restante, excede: excede};
    };

    const actualizarFormulario = function () {
        const estados = destinos.map(actualizarDestino);
        const completo = estados.every(function (estado) {
            return !estado.excede && Math.abs(estado.restante) < 0.001;
        });
        if (botonFinal) {
            botonFinal.disabled = !(completo && botonFinal.dataset.baseConfirmable === "true");
            botonFinal.title = botonFinal.disabled
                ? "Para confirmar deben quedar conciliadas todas las salidas y compras externas de la visita."
                : "La captura justifica todo el material pendiente de la visita.";
        }
        return estados;
    };

    form.querySelectorAll(".devolucion-cantidad-destino").forEach(function (input) {
        input.addEventListener("input", actualizarFormulario);
        input.addEventListener("change", actualizarFormulario);
    });

    fotoGeneral?.addEventListener("change", function () {
        const archivo = this.files?.[0];
        if (!previewGeneral) return;
        if (!archivo) {
            previewGeneral.classList.add("d-none");
            previewGeneral.removeAttribute("src");
            return;
        }
        previewGeneral.src = URL.createObjectURL(archivo);
        previewGeneral.classList.remove("d-none");
    });

    document.querySelectorAll(".grupo-distribucion").forEach(function (grupo) {
        const usar = grupo.querySelector(".usar-grupo");
        const consumo = grupo.querySelector(".consumo-grupo");
        const actualizar = function () {
            consumo.disabled = !usar.checked;
            let restante = Math.max(0, numero(consumo.value));
            const filas = Array.from(grupo.querySelectorAll(".fila-distribucion"));
            const orden = filas.slice().sort(function (a, b) {
                return (a.dataset.origen === "COTIZACION" ? 0 : 1)
                    - (b.dataset.origen === "COTIZACION" ? 0 : 1);
            });
            const asignado = new Map();
            orden.forEach(function (fila) {
                const pendiente = numero(fila.dataset.pendiente);
                const utilizado = Math.min(pendiente, restante);
                restante -= utilizado;
                asignado.set(fila, utilizado);
            });
            filas.forEach(function (fila) {
                const pendiente = numero(fila.dataset.pendiente);
                const utilizado = asignado.get(fila) || 0;
                fila.querySelector(".prev-consumido").textContent = usar.checked ? utilizado.toFixed(2) : "—";
                fila.querySelector(".prev-devuelto").textContent = usar.checked ? (pendiente - utilizado).toFixed(2) : "—";
            });
        };
        usar.addEventListener("change", actualizar);
        consumo.addEventListener("input", actualizar);
        actualizar();
    });

    form.addEventListener("submit", function (event) {
        const submitter = event.submitter;
        const esDistribucion = submitter?.name === "accion_distribucion";
        if (esDistribucion) return;
        const estados = actualizarFormulario();
        const hayMovimiento = estados.some(function (estado) { return estado.nuevaCaptura > 0; });
        const excede = estados.some(function (estado) { return estado.excede; });
        const esFinal = submitter?.value === "confirmar_regreso";
        const hayRegresoFisico = Array.from(
            form.querySelectorAll('.devolucion-destino[data-condicion="BUENO"], .devolucion-destino[data-condicion="DANADO"], .devolucion-destino[data-condicion="INCOMPLETO"]')
        ).some(function (fila) {
            return numero(fila.querySelector(".devolucion-cantidad-destino")?.value) > 0;
        });

        const cierreSinMovimientos = esFinal &&
            estados.every(function (estado) {
                return !estado.excede && Math.abs(estado.restante) < 0.001;
            });

        if ((!hayMovimiento && !cierreSinMovimientos) || excede) {
            event.preventDefault();
            window.SiPREsModal.informar({
                titulo: excede ? "Cantidades excedidas" : "Falta una cantidad",
                mensaje: excede
                    ? "Corrige las partidas cuya nueva captura supera la cantidad pendiente."
                    : "Captura al menos una cantidad para guardar el avance.",
                variante: "warning",
            });
            return;
        }
        if (hayRegresoFisico && !evidenciaGeneralCompleta && !fotoGeneral?.files?.length) {
            event.preventDefault();
            window.SiPREsModal.informar({
                titulo: "Falta la evidencia",
                mensaje: "Debes tomar o subir la fotografía general del material que regresó.",
                variante: "warning",
            });
            fotoGeneral?.focus();
            return;
        }
        if (form.dataset.sipresConfirmado === "true") {
            Array.from(form.querySelectorAll("button[type='submit']")).forEach(function (boton) {
                boton.disabled = true;
            });
            return;
        }

        event.preventDefault();
        window.SiPREsModal.confirmar({
            titulo: esFinal ? "Confirmar regreso y liberar personal" : "Guardar avance de conciliación",
            mensaje: esFinal
                ? "Se registrarán todos los destinos y se liberará únicamente al personal seleccionado."
                : "Se registrará este avance sin liberar personal ni concluir la visita.",
            variante: esFinal ? "warning" : "primary",
            textoConfirmar: esFinal ? "Confirmar regreso y liberar personal" : "Guardar avance de conciliación",
            onConfirmar: function () {
                form.dataset.sipresConfirmado = "true";
                form.requestSubmit(submitter);
            },
        });
    });

    actualizarFormulario();
});
