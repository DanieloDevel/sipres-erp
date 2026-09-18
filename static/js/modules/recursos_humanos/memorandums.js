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

    selectorDia.addEventListener("change", function () {
        const dia = dias.find((item) => String(item.id) === this.value);
        if (!dia) {
            return;
        }
        fechaInicio.value = dia.fecha_inicio;
        fechaFin.value = dia.fecha_fin;
        reincorporacion.value = siguienteDiaHabil(dia.fecha_fin);
        if (!asunto.value.trim()) {
            asunto.value = dia.nombre;
        }
        actualizarVista();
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
