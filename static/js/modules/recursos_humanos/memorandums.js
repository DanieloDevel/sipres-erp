document.addEventListener("DOMContentLoaded", function () {
    const meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
    const fechaLarga = function (valor) {
        if (!valor) return "[FECHA]";
        const partes = valor.split("-").map(Number);
        return `${String(partes[2]).padStart(2, "0")} de ${meses[partes[1] - 1]} del ${partes[0]}`;
    };
    const searchInput = document.getElementById("memorandumSearch");

    if (searchInput) {
        searchInput.addEventListener("input", function () {
            const query = this.value.trim().toLowerCase();
            const rows = document.querySelectorAll("tr[data-search]");

            rows.forEach(function (row) {
                const text = row.dataset.search.toLowerCase();
                row.style.display = text.includes(query) ? "" : "none";
            });
        });
    }

    const datosNode = document.getElementById("memorandumDiasNoLaborables");
    const empresasNode = document.getElementById("memorandumEmpresas");
    const trabajadoresNode = document.getElementById("memorandumTrabajadores");
    if (!datosNode || !empresasNode || !trabajadoresNode) {
    return;
}

    const dias = JSON.parse(datosNode.textContent);
    const empresas = JSON.parse(empresasNode.textContent);
    const trabajadores = JSON.parse(trabajadoresNode.textContent);
    const siguienteDiaHabil = function (valor) {
        if (!valor) return "";
        const cursor = new Date(`${valor}T12:00:00`);
        while (true) {
            cursor.setDate(cursor.getDate() + 1);
            const iso = `${cursor.getFullYear()}-${String(cursor.getMonth() + 1).padStart(2, "0")}-${String(cursor.getDate()).padStart(2, "0")}`;
            const bloqueado = dias.some((dia) => dia.fecha_inicio <= iso && dia.fecha_fin >= iso);
            if (cursor.getDay() !== 0 && !bloqueado) return iso;
        }
    };
    const fechaInicio = document.getElementById("id_fecha_relacionada");
    const fechaFin = document.getElementById("id_fecha_fin_periodo");
    const fechaEmision = document.getElementById("id_fecha_emision");
    const reincorporacion = document.getElementById("id_fecha_reincorporacion");
    const selectorEmpresa = document.getElementById("id_empresa");
    const selectorTipo = document.getElementById("id_tipo_destinatario");
    const selectorArea = document.getElementById("id_area");
    const selectorTrabajador = document.getElementById("id_trabajador");
    const asunto = document.getElementById("id_asunto");
    const campoEmpresa = document.getElementById("memorandumCampoEmpresa");
    const campoArea = document.getElementById("memorandumCampoArea");
    const campoTrabajador = document.getElementById("memorandumCampoTrabajador");
    const campoColectivo = document.getElementById("memorandumCampoColectivo");
    const buscarDestinatario = document.getElementById("memorandumBuscarDestinatario");
    const resultadosDestinatarios = document.getElementById("memorandumResultadosDestinatarios");
    const destinatariosSeleccionados = document.getElementById("memorandumDestinatariosSeleccionados");
    let temporizadorBusqueda = null;

    const nombresDestinatarios = function () {
        return Array.from(
            destinatariosSeleccionados?.querySelectorAll("[data-recipient-name]") || []
        ).map((elemento) => elemento.dataset.recipientName);
    };

    const quitarDestinatario = function (id) {
        document.querySelectorAll(`input[name="destinatarios"][value="${id}"]`).forEach(
            (input) => input.remove()
        );
        destinatariosSeleccionados?.querySelector(`[data-recipient-id="${id}"]`)?.remove();
        actualizarVista();
    };

    const enlazarChip = function (chip) {
        chip.querySelector("button")?.addEventListener("click", function () {
            quitarDestinatario(chip.dataset.recipientId);
        });
    };

    const agregarDestinatario = function (trabajador) {
        if (document.querySelector(`input[name="destinatarios"][value="${trabajador.id}"]`)) {
            return;
        }
        const input = document.createElement("input");
        input.type = "hidden";
        input.name = "destinatarios";
        input.value = trabajador.id;
        campoColectivo.appendChild(input);

        const chip = document.createElement("span");
        chip.className = "memorandum-recipient-chip";
        chip.dataset.recipientId = trabajador.id;
        chip.dataset.recipientName = trabajador.nombre;
        chip.innerHTML = `<span></span><button type="button" aria-label="Quitar"><i class="bi bi-x"></i></button>`;
        chip.querySelector("span").textContent = trabajador.nombre;
        enlazarChip(chip);
        destinatariosSeleccionados.appendChild(chip);
        actualizarVista();
    };

    const actualizarReincorporacion = function () {
    const fechaBase = fechaFin.value || fechaInicio.value;

        if (!fechaBase) {
            reincorporacion.value = "";
            actualizarVista();
            return;
        }

        reincorporacion.value = siguienteDiaHabil(fechaBase);
        actualizarVista();
    };

    const textoOpcion = (selector) => selector && selector.selectedIndex >= 0
        ? selector.options[selector.selectedIndex].text.trim() : "";

    const actualizarVista = function () {
        const empresa = empresas.find((item) => String(item.id) === selectorEmpresa.value);
        const razonSocial = empresa ? empresa.razon_social : "[EMPRESA]";
        const representante = empresa && empresa.representante_legal
            ? empresa.representante_legal : "JAIME ANTONIO SÁNCHEZ ANDRADE";
        let destinatario = "A TODO EL PERSONAL DE LA EMPRESA";
        if (selectorTipo.value === "EMPRESA") destinatario = `A TODO EL PERSONAL DE ${razonSocial}`;
        if (selectorTipo.value === "AREA") destinatario = `AL ÁREA DE ${textoOpcion(selectorArea).toUpperCase() || "[ÁREA]"}`;
        if (selectorTipo.value === "TRABAJADOR") destinatario = textoOpcion(selectorTrabajador).toUpperCase() || "[TRABAJADOR]";
        if (selectorTipo.value === "TRABAJADORES") {
            const nombres = nombresDestinatarios();
            destinatario = nombres.length
                ? `A: ${nombres.join(", ").toUpperCase()}`
                : "[TRABAJADORES SELECCIONADOS]";
        }

        document.getElementById("previewLugar").textContent = empresa && empresa.lugar_firma ? empresa.lugar_firma : "Xalapa, Ver.";
        document.getElementById("previewFechaEmision").textContent = fechaLarga(fechaEmision.value);
        document.getElementById("previewEmpresa").textContent = razonSocial.toUpperCase();
        document.getElementById("previewEmpresaCuerpo").textContent = razonSocial;
        document.getElementById("previewRepresentante").textContent = representante;
        document.getElementById("previewFirmaNombre").textContent = representante.toUpperCase();
        document.getElementById("previewDestinatario").textContent = destinatario;
        document.getElementById("previewAsunto").textContent = asunto.value.trim().toUpperCase() || "[TÍTULO O MOTIVO]";
        const periodo = !fechaFin.value || fechaInicio.value === fechaFin.value
            ? `el ${fechaLarga(fechaInicio.value)},` : `del ${fechaLarga(fechaInicio.value)} al ${fechaLarga(fechaFin.value)},`;
        document.getElementById("previewPeriodo").textContent = fechaInicio.value ? periodo : "";
        document.getElementById("previewReincorporacion").textContent = fechaLarga(reincorporacion.value);
    };

    const actualizarCamposDestinatario = function () {
        const tipo = selectorTipo.value;
        campoEmpresa.hidden = tipo === "TRABAJADOR";
        campoArea.hidden = tipo !== "AREA";
        campoTrabajador.hidden = tipo !== "TRABAJADOR";
        campoColectivo.hidden = tipo !== "TRABAJADORES";
    };

    selectorTipo.addEventListener("change", function () {
        actualizarCamposDestinatario();
        actualizarVista();
    });

    selectorTrabajador.addEventListener("change", function () {
        const trabajador = trabajadores.find((item) => String(item.id) === this.value);
        if (trabajador && trabajador.empresa_id) {
            selectorEmpresa.value = String(trabajador.empresa_id);
        }
        actualizarVista();
    });

    destinatariosSeleccionados?.querySelectorAll(".memorandum-recipient-chip").forEach(enlazarChip);

    buscarDestinatario?.addEventListener("input", function () {
        window.clearTimeout(temporizadorBusqueda);
        const termino = this.value.trim();
        if (termino.length < 2) {
            resultadosDestinatarios.hidden = true;
            resultadosDestinatarios.innerHTML = "";
            return;
        }
        temporizadorBusqueda = window.setTimeout(function () {
            const parametros = new URLSearchParams({q: termino});
            if (selectorEmpresa.value) parametros.set("empresa", selectorEmpresa.value);
            fetch(`${campoColectivo.dataset.searchUrl}?${parametros.toString()}`, {
                headers: {"X-Requested-With": "XMLHttpRequest"}
            })
                .then((respuesta) => respuesta.json())
                .then((datos) => {
                    resultadosDestinatarios.innerHTML = "";
                    datos.resultados.forEach((trabajador) => {
                        const boton = document.createElement("button");
                        boton.type = "button";
                        boton.className = "memorandum-recipient-result";
                        boton.innerHTML = `<strong></strong><small></small>`;
                        boton.querySelector("strong").textContent = trabajador.nombre;
                        boton.querySelector("small").textContent = `${trabajador.area} · ${trabajador.puesto}`;
                        boton.addEventListener("click", function () {
                            agregarDestinatario(trabajador);
                            resultadosDestinatarios.hidden = true;
                            buscarDestinatario.value = "";
                        });
                        resultadosDestinatarios.appendChild(boton);
                    });
                    if (!datos.resultados.length) {
                        resultadosDestinatarios.textContent = "Sin coincidencias.";
                    }
                    resultadosDestinatarios.hidden = false;
                });
        }, 250);
    });
    fechaInicio.addEventListener("change", actualizarReincorporacion);
    fechaFin.addEventListener("change", actualizarReincorporacion);

    [fechaEmision, reincorporacion, selectorEmpresa, asunto, selectorArea].forEach(
        function (campo) {
            if (campo) {
                campo.addEventListener("change", actualizarVista);
            }
        }
    );
    if (selectorTipo.value === "TRABAJADOR" && selectorTrabajador.value) {
        const trabajadorInicial = trabajadores.find(
            (item) => String(item.id) === selectorTrabajador.value
        );
        if (trabajadorInicial && trabajadorInicial.empresa_id) {
            selectorEmpresa.value = String(trabajadorInicial.empresa_id);
        }
    }
    if (
        (fechaInicio.value || fechaFin.value)
        && !reincorporacion.value
    ) {
        actualizarReincorporacion();
    }
    actualizarCamposDestinatario();
    actualizarVista();
});
