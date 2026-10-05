(() => {
    const root = document.querySelector('[data-contrato-borrador-form]');
    if (!root) return;

    const trabajador = root.querySelector('#id_trabajador');
    const relacion = root.querySelector('#id_tipo_relacion');
    const regimen = root.querySelector('#id_tipo_regimen_inicial');
    const diasRegimen = root.querySelector('#id_dias_regimen_inicial');
    const fechaInicio = root.querySelector('#id_fecha_inicio');
    const fechaFin = root.querySelector('#id_fecha_fin');
    const plantilla = root.querySelector('#id_plantilla');
    const datos = JSON.parse(document.querySelector('#trabajadores-contrato-data')?.textContent || '{}');
    const plantillas = JSON.parse(document.querySelector('#plantillas-contrato-data')?.textContent || '[]');

    function parseFecha(valor) {
        const partes = (valor || '').split('-').map(Number);
        if (partes.length !== 3 || partes.some(Number.isNaN)) return null;
        return new Date(Date.UTC(partes[0], partes[1] - 1, partes[2]));
    }

    function formatoFecha(valor) {
        const fecha = parseFecha(valor);
        return fecha
            ? new Intl.DateTimeFormat('es-MX', { timeZone: 'UTC' }).format(fecha)
            : '—';
    }

    function sumarVigencia(inicio, etapa) {
        const fecha = parseFecha(inicio);
        if (!fecha) return '';
        if ((etapa || '').startsWith('PRUEBA_')) {
            fecha.setUTCDate(fecha.getUTCDate() + 29);
        } else {
            const dia = fecha.getUTCDate();
            fecha.setUTCFullYear(fecha.getUTCFullYear() + 1);
            if (fecha.getUTCDate() !== dia) fecha.setUTCDate(0);
            fecha.setUTCDate(fecha.getUTCDate() - 1);
        }
        return fecha.toISOString().slice(0, 10);
    }

    function tipoPlantilla(etapa) {
        return (etapa || '').startsWith('PRUEBA_')
            ? 'CONTRATO_PRUEBA_30_DIAS'
            : ['ANUAL', 'RENOVACION_ANUAL'].includes(etapa)
                ? 'CONTRATO_1_ANIO'
                : '';
    }

    function actualizarPlantillas(info) {
        if (!plantilla) return;
        const seleccionAnterior = plantilla.value;
        const compatibles = plantillas.filter((item) => (
            String(item.empresa_id) === String(info.empresa_id || '')
            && item.tipo_documento === tipoPlantilla(info.etapa_codigo)
        ));
        plantilla.replaceChildren(new Option('Pendiente de seleccionar', ''));
        compatibles.forEach((item) => plantilla.add(new Option(item.nombre, String(item.id))));
        if (compatibles.some((item) => String(item.id) === seleccionAnterior)) {
            plantilla.value = seleccionAnterior;
        } else {
            const predeterminada = compatibles.find((item) => item.predeterminada);
            plantilla.value = String((predeterminada || (compatibles.length === 1 && compatibles[0]))?.id || '');
        }
        const resumen = root.querySelector('[data-plantilla-resumen]');
        if (resumen) resumen.textContent = plantilla.selectedOptions[0]?.text || 'Pendiente de seleccionar';
        const selector = root.querySelector('[data-plantilla-selector]');
        if (selector) selector.hidden = compatibles.length <= 1;
    }

    function actualizar() {
        const info = datos[trabajador?.value] || {};
        const etapa = info.etapa_codigo || '';
        const esPrueba = etapa.startsWith('PRUEBA_');
        const esAnual = ['ANUAL', 'RENOVACION_ANUAL'].includes(etapa);

        root.querySelector('[data-trabajador-empresa]').textContent = info.empresa || 'Selecciona un trabajador';
        root.querySelector('[data-trabajador-area]').textContent = info.area || '—';
        root.querySelector('[data-trabajador-puesto]').textContent = info.puesto || '—';
        root.querySelector('[data-etapa-contractual]').textContent = info.etapa_nombre || 'Selecciona un trabajador';
        root.querySelector('[data-etapa-contractual-mensaje]').textContent = info.etapa_mensaje || '';
        root.querySelector('[data-modalidad-resumen]').textContent = esPrueba || esAnual ? 'Tiempo determinado' : '—';
        root.querySelector('[data-regimen-resumen]').textContent = esPrueba ? 'Periodo de prueba' : esAnual ? 'Ninguno' : '—';
        root.querySelector('[data-duracion-resumen]').textContent = esPrueba ? '30 días' : esAnual ? '1 año' : '—';

        if (esPrueba || esAnual) {
            relacion.value = 'TIEMPO_DETERMINADO';
            regimen.value = esPrueba ? 'PRUEBA' : 'NINGUNO';
            diasRegimen.value = esPrueba ? '30' : '';
            if (!fechaInicio.value && info.fecha_inicio_sugerida) fechaInicio.value = info.fecha_inicio_sugerida;
            fechaFin.value = sumarVigencia(fechaInicio.value, etapa);
        }
        root.querySelector('[data-fecha-fin-resumen]').textContent = formatoFecha(fechaFin.value);
        actualizarPlantillas(info);
        const boton = root.querySelector('[data-guardar-borrador]');
        if (boton) boton.disabled = !esPrueba && !esAnual;
    }

    trabajador?.addEventListener('change', () => {
        fechaInicio.value = '';
        fechaFin.value = '';
        actualizar();
    });
    fechaInicio?.addEventListener('change', actualizar);
    plantilla?.addEventListener('change', () => {
        const resumen = root.querySelector('[data-plantilla-resumen]');
        if (resumen) resumen.textContent = plantilla.selectedOptions[0]?.text || 'Pendiente de seleccionar';
    });
    actualizar();
})();
