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
    const btnPrimerPendiente = document.getElementById("btnIrPrimerPendiente");
    const flowFoto = document.querySelector('[data-flow-state="foto"]');
    const flowPartidas = document.querySelector('[data-flow-state="partidas"]');
    const flowObservaciones = document.querySelector('[data-flow-state="observaciones"]');
    const flowConfirmacion = document.querySelector('[data-flow-state="confirmacion"]');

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

    // Milímetros enteros: evita redondear los metros a dos decimales como las partidas convencionales.
    const filasLongitudinales = Array.from(form.querySelectorAll('.conciliacion-longitudinal-partida'));
    const mm = (value) => {
        const texto = String(value ?? '').trim();
        if (!/^\d+(?:\.\d{1,3})?$/.test(texto)) return null;
        const [entero, fraccion = ''] = texto.split('.');
        const n = Number(entero) * 1000 + Number(fraccion.padEnd(3, '0'));
        return Number.isSafeInteger(n) && n <= 9999999999999 ? n : null;
    };
    const metros = n => (n / 1000).toFixed(3) + ' m';
    const actualizarLongitudinal = fila => {
        const seleccion = fila.querySelector('.js-long-seleccionar');
        const activa = Boolean(seleccion?.checked);
        const campos = fila.querySelector('.js-long-campos');
        const destino = fila.querySelector('.js-long-destino');
        const nota = fila.querySelector('.js-long-nota');
        const principal = fila.querySelector('.js-long-principal');
        campos?.querySelectorAll('input, textarea, select').forEach(el => { el.disabled = !activa; });
        if (fila.dataset.tipo === 'resolver') {
            const valido = !activa || (destino.value !== 'PENDIENTE' && Boolean(nota.value.trim()));
            return {activa, valido, completa: activa && valido, fisico: false};
        }
        const entregado = mm(fila.dataset.entregado);
        const original = mm(principal.value);
        const tramos = fila.querySelector('.js-long-tramos').value.split(/\r?\n/).map(x => x.trim()).filter(Boolean).map(mm);
        const recuperado = (original ?? 0) + tramos.reduce((sum, x) => sum + (x ?? 0), 0);
        const diferencia = entregado - recuperado;
        const validaMedida = entregado !== null && original !== null && tramos.length <= 100 && tramos.every(x => x !== null && x > 0) && diferencia >= 0;
        const validaNota = diferencia <= 0 || destino.value === 'PENDIENTE' || Boolean(nota.value.trim());
        const valido = !activa || (validaMedida && validaNota);
        const estado = original === null ? '—' : original === 0 ? 'No regresa la original' : fila.dataset.presentacion === 'TRAMO' ? 'Pedacería' : original === entregado && fila.dataset.estadoUso === 'NUEVO' ? 'Bobina nueva' : 'Bobina usada';
        fila.querySelector('.js-long-estado').textContent = estado;
        fila.querySelector('.js-long-recuperado').textContent = validaMedida ? metros(recuperado) : '—';
        fila.querySelector('.js-long-diferencia').textContent = validaMedida ? metros(diferencia) : '—';
        fila.querySelector('.js-long-consumo').textContent = validaMedida && destino.value === 'CONSUMIDO' ? metros(diferencia) : '0.000 m';
        fila.querySelector('.js-long-error').textContent = !activa || valido ? '' : !validaMedida ? 'Indica el metraje original restante (0 si no regresa) y verifica que la suma no exceda lo entregado. Usa hasta tres decimales.' : 'Justifica el destino de la diferencia.';
        return {activa, valido, completa: activa && valido && (diferencia === 0 || destino.value !== 'PENDIENTE'), fisico: activa && valido && recuperado > 0};
    };
    const estadosLongitudinales = () => filasLongitudinales.map(actualizarLongitudinal);

    const actualizarFlujo = function (estados, longitudinales) {
        const fotoLista = evidenciaGeneralCompleta || Boolean(fotoGeneral?.files?.length);
        if (flowFoto) {
            flowFoto.textContent = fotoLista ? "Lista" : "Si hay regreso físico";
            flowFoto.classList.toggle("is-ready", fotoLista);
            flowFoto.classList.toggle("is-current", !fotoLista);
        }
        const partidasCompletas = estados.every(function (estado) {
            return !estado.excede && Math.abs(estado.restante) < 0.001;
        }) && longitudinales.every(function (estado) { return estado.completa; });
        const hayCaptura = estados.some(function (estado) { return estado.nuevaCaptura > 0; }) || longitudinales.some(function (estado) { return estado.activa; });
        if (flowPartidas) {
            flowPartidas.textContent = partidasCompletas ? "Captura completa" : (hayCaptura ? "En proceso" : "Pendientes");
            flowPartidas.classList.toggle("is-ready", partidasCompletas);
            flowPartidas.classList.toggle("is-current", !partidasCompletas);
        }
        if (flowObservaciones) {
            const tieneObs = Boolean((document.getElementById("observaciones")?.value || "").trim());
            flowObservaciones.textContent = tieneObs ? "Capturadas" : "Opcional";
            flowObservaciones.classList.toggle("is-ready", tieneObs);
            flowObservaciones.classList.remove("is-current");
        }
        if (flowConfirmacion) {
            const listo = botonFinal && !botonFinal.disabled && (fotoLista || !longitudinales.some(e => e.fisico) && !Array.from(form.querySelectorAll('.devolucion-destino[data-condicion="BUENO"], .devolucion-destino[data-condicion="DANADO"], .devolucion-destino[data-condicion="INCOMPLETO"]')).some(f => numero(f.querySelector(".devolucion-cantidad-destino")?.value) > 0));
            flowConfirmacion.textContent = listo ? "Listo para confirmar" : "Último paso";
            flowConfirmacion.classList.toggle("is-ready", Boolean(listo));
            flowConfirmacion.classList.toggle("is-current", !listo);
        }
    };

    const resaltarTarjetas = function () {
        filasLongitudinales.forEach(function (fila) {
            const activa = Boolean(fila.querySelector('.js-long-seleccionar')?.checked);
            fila.classList.toggle('is-selected', activa);
        });
    };

    const irAlPrimerPendiente = function () {
        const estados = actualizarFormulario();
        const longitudinales = estadosLongitudinales();
        const regresoFisico = longitudinales.some(e => e.fisico) || Array.from(form.querySelectorAll('.devolucion-destino[data-condicion="BUENO"], .devolucion-destino[data-condicion="DANADO"], .devolucion-destino[data-condicion="INCOMPLETO"]')).some(f => numero(f.querySelector('.devolucion-cantidad-destino')?.value) > 0);
        let el = null;
        if (regresoFisico && !evidenciaGeneralCompleta && !fotoGeneral?.files?.length) el = fotoGeneral;
        if (!el) {
            const i = longitudinales.findIndex(e => !e.completa);
            if (i >= 0) {
                const fila = filasLongitudinales[i];
                const check = fila.querySelector('.js-long-seleccionar');
                el = !check.checked ? check : (fila.querySelector('.js-long-principal') || fila.querySelector('.js-long-destino'));
            }
        }
        if (!el && estados.some(e => e.excede || Math.abs(e.restante) >= 0.001)) {
            el = document.querySelector('.dv-u2-panel tr:not([hidden]) .dv-u2-state.pending')?.closest('tr')?.querySelector('button') || document.querySelector('.dv-u2-panel') || document.querySelector('#seccionConciliacion');
        }
        if (!el) el = document.querySelector('#seccionCierre');
        if (el) {
            el.scrollIntoView({behavior: 'smooth', block: 'center'});
            if (typeof el.focus === 'function') el.focus({preventScroll: true});
        }
    };

    const actualizarFormulario = function () {
        const estados = destinos.map(actualizarDestino);
        const longitudinales = estadosLongitudinales();
        const completo = estados.every(function (estado) {
            return !estado.excede && Math.abs(estado.restante) < 0.001;
        }) && longitudinales.every(estado => estado.completa);
        if (botonFinal) {
            botonFinal.disabled = !(completo && botonFinal.dataset.baseConfirmable === "true");
            botonFinal.title = botonFinal.disabled
                ? "Para confirmar deben quedar conciliadas todas las salidas y compras externas de la visita."
                : "La captura justifica todo el material pendiente de la visita.";
        }
        resaltarTarjetas();
        actualizarFlujo(estados, longitudinales);
        return estados;
    };

    form.querySelectorAll(".devolucion-cantidad-destino").forEach(function (input) {
        input.addEventListener("input", actualizarFormulario);
        input.addEventListener("change", actualizarFormulario);
    });

    filasLongitudinales.forEach(fila => {
        fila.addEventListener('input', actualizarFormulario);
        fila.addEventListener('change', actualizarFormulario);
    });

    fotoGeneral?.addEventListener("change", function () {
        const archivo = this.files?.[0];
        if (!previewGeneral) return;
        if (!archivo) {
            previewGeneral.classList.add("d-none");
            previewGeneral.removeAttribute("src");
            actualizarFormulario();
            return;
        }
        previewGeneral.src = URL.createObjectURL(archivo);
        previewGeneral.classList.remove("d-none");
        actualizarFormulario();
    });

    document.getElementById("observaciones")?.addEventListener("input", actualizarFormulario);
    btnPrimerPendiente?.addEventListener("click", irAlPrimerPendiente);

    document.querySelectorAll(".dv-flow-step").forEach(function (link) {
        link.addEventListener("click", function () {
            document.querySelectorAll(".dv-flow-step").forEach(function (item) { item.classList.remove("is-current"); });
            this.classList.add("is-current");
        });
    });

    document.querySelectorAll(".devolucion-item").forEach(function (item) {
        item.querySelectorAll('.devolucion-cantidad-destino, textarea, input[type="file"], input[type="checkbox"]').forEach(function (campo) {
            campo.addEventListener('input', function () { item.classList.add('is-selected'); });
            campo.addEventListener('change', function () { item.classList.add('is-selected'); });
        });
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
        const longitudinales = estadosLongitudinales();
        const hayMovimiento = estados.some(function (estado) { return estado.nuevaCaptura > 0; }) || longitudinales.some(estado => estado.activa);
        const excede = estados.some(function (estado) { return estado.excede; }) || longitudinales.some(estado => !estado.valido);
        const esFinal = submitter?.value === "confirmar_regreso";
        const hayRegresoFisico = Array.from(
            form.querySelectorAll('.devolucion-destino[data-condicion="BUENO"], .devolucion-destino[data-condicion="DANADO"], .devolucion-destino[data-condicion="INCOMPLETO"]')
        ).some(function (fila) {
            return numero(fila.querySelector(".devolucion-cantidad-destino")?.value) > 0;
        }) || longitudinales.some(estado => estado.fisico);

        const cierreSinMovimientos = esFinal &&
            estados.every(function (estado) {
                return !estado.excede && Math.abs(estado.restante) < 0.001;
            }) && longitudinales.every(estado => estado.completa);

        if ((!hayMovimiento && !cierreSinMovimientos) || excede || (esFinal && !longitudinales.every(estado => estado.completa))) {
            event.preventDefault();
            window.SiPREsModal.informar({
                titulo: excede ? "Cantidades excedidas" : "Falta una cantidad",
                mensaje: excede
                    ? "Corrige las cantidades o justificaciones de las partidas seleccionadas."
                    : esFinal ? "Completa la conciliación de todas las presentaciones pendientes." : "Captura al menos una cantidad para guardar el avance.",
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
            if (form.dataset.sipresEnviando === "true") {
                event.preventDefault();
                return;
            }
            form.dataset.sipresEnviando = "true";
            // Mantener el submitter habilitado: su name/value (accion) forma parte del POST.
            Array.from(form.querySelectorAll("button[type='submit']")).forEach(function (boton) {
                if (boton !== submitter) boton.disabled = true;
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
