(() => {
    const root = document.querySelector('[data-contrato-borrador-form]');
    if (!root) return;

    const relacion = root.querySelector('#id_tipo_relacion');
    const regimen = root.querySelector('#id_tipo_regimen_inicial');
    const diasRegimen = root.querySelector('#id_dias_regimen_inicial');
    const fechaInicio = root.querySelector('#id_fecha_inicio');
    const fechaFin = root.querySelector('#id_fecha_fin');
    const trabajador = root.querySelector('#id_trabajador');
    const plantilla = root.querySelector('#id_plantilla');
    const preset = root.querySelector('#duracionPreset');
    const cantidad = root.querySelector('#duracionCantidad');
    const unidad = root.querySelector('#duracionUnidad');
    const datos = JSON.parse(document.querySelector('#trabajadores-contrato-data')?.textContent || '{}');
    const plantillas = JSON.parse(document.querySelector('#plantillas-contrato-data')?.textContent || '[]');
    const tipoPlantillaPorRelacion = {
        TIEMPO_INDETERMINADO: 'TIEMPO_INDETERMINADO',
        TIEMPO_DETERMINADO: 'TIEMPO_DETERMINADO',
        OBRA_DETERMINADA: 'OBRA_DETERMINADA',
        TEMPORADA: 'TEMPORADA',
    };

    const esIndeterminado = () => relacion?.value === 'TIEMPO_INDETERMINADO';

    function diasVigencia() {
        const inicio = parseFecha(fechaInicio?.value);
        const fin = parseFecha(fechaFin?.value);
        if (!inicio || !fin || fin < inicio) return null;
        return Math.floor((fin - inicio) / 86400000) + 1;
    }

    function actualizarOpcionPrueba() {
        const opcionPrueba = Array.from(regimen?.options || []).find((opcion) => opcion.value === 'PRUEBA');
        if (!opcionPrueba) return;
        const modalidad = relacion?.value;
        const admite = modalidad === 'TIEMPO_INDETERMINADO'
            || (modalidad === 'TIEMPO_DETERMINADO' && (diasVigencia() || 0) > 180);
        opcionPrueba.disabled = !admite;
        if (!admite && regimen.value === 'PRUEBA') regimen.value = 'NINGUNO';
    }

    function actualizarTrabajador() {
        const info = datos[trabajador?.value] || {};
        root.querySelector('[data-trabajador-empresa]').textContent = info.empresa || 'Selecciona un trabajador';
        root.querySelector('[data-trabajador-area]').textContent = info.area || '—';
        root.querySelector('[data-trabajador-puesto]').textContent = info.puesto || '—';
    }

    function actualizarPlantillas() {
        if (!plantilla) return;
        const seleccionAnterior = plantilla.value;
        const empresaId = String(datos[trabajador?.value]?.empresa_id || '');
        const tipoDocumento = tipoPlantillaPorRelacion[relacion?.value];
        const compatibles = plantillas.filter((item) => (
            String(item.empresa_id) === empresaId && item.tipo_documento === tipoDocumento
        ));
        plantilla.replaceChildren(new Option('Pendiente de seleccionar', ''));
        compatibles.forEach((item) => plantilla.add(new Option(item.nombre, String(item.id))));
        if (compatibles.some((item) => String(item.id) === seleccionAnterior)) {
            plantilla.value = seleccionAnterior;
            return;
        }
        const predeterminada = compatibles.find((item) => item.predeterminada);
        plantilla.value = predeterminada ? String(predeterminada.id) : '';
    }

    function actualizarVisibilidad() {
        actualizarOpcionPrueba();
        const prueba = regimen?.value === 'PRUEBA';
        root.querySelector('[data-regimen-dias]').hidden = !prueba;
        if (!prueba && diasRegimen) diasRegimen.value = '';

        const indeterminado = esIndeterminado();
        root.querySelector('[data-temporalidad]').hidden = indeterminado;
        root.querySelector('[data-fecha-fin-container]').hidden = indeterminado;
        root.querySelector('[data-presets-container]').hidden = indeterminado;
        root.querySelectorAll('[data-duracion-personalizada]').forEach((elemento) => {
            elemento.hidden = indeterminado;
        });
        if (indeterminado && fechaFin) fechaFin.value = '';
    }

    function parseFecha(valor) {
        const partes = (valor || '').split('-').map(Number);
        if (partes.length !== 3 || partes.some(Number.isNaN)) return null;
        return new Date(Date.UTC(partes[0], partes[1] - 1, partes[2]));
    }

    function sumarCalendario(inicio, valor, tipo) {
        let fin;
        if (tipo === 'dias') {
            fin = new Date(inicio);
            fin.setUTCDate(fin.getUTCDate() + valor);
        } else {
            const meses = tipo === 'anios' ? valor * 12 : valor;
            const anio = inicio.getUTCFullYear();
            const mesObjetivo = inicio.getUTCMonth() + meses;
            const dia = inicio.getUTCDate();
            const ultimoDia = new Date(Date.UTC(anio, mesObjetivo + 1, 0)).getUTCDate();
            fin = new Date(Date.UTC(anio, mesObjetivo, Math.min(dia, ultimoDia)));
        }
        // La vigencia es inclusiva: 30 días desde el día 1 terminan el día 30.
        fin.setUTCDate(fin.getUTCDate() - 1);
        return fin.toISOString().slice(0, 10);
    }

    function calcular(valor, tipo) {
        const inicio = parseFecha(fechaInicio?.value);
        if (!inicio || !Number.isInteger(valor) || valor <= 0 || esIndeterminado()) return;
        fechaFin.value = sumarCalendario(inicio, valor, tipo);
        fechaFin.dispatchEvent(new Event('change', { bubbles: true }));
    }

    preset?.addEventListener('change', () => {
        if (!preset.value) return;
        const [valor, tipo] = preset.value.split(':');
        calcular(Number(valor), tipo);
    });
    root.querySelector('[data-calcular-fecha]')?.addEventListener('click', () => {
        calcular(Number(cantidad.value), unidad.value);
    });
    trabajador?.addEventListener('change', actualizarTrabajador);
    trabajador?.addEventListener('change', actualizarPlantillas);
    relacion?.addEventListener('change', () => {
        actualizarVisibilidad();
        actualizarPlantillas();
    });
    regimen?.addEventListener('change', actualizarVisibilidad);
    fechaInicio?.addEventListener('change', actualizarVisibilidad);
    fechaFin?.addEventListener('change', actualizarVisibilidad);
    actualizarTrabajador();
    actualizarPlantillas();
    actualizarVisibilidad();
})();
