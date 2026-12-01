/* Flujo de selección Emisor -> Cotización autorizada. */
document.addEventListener('DOMContentLoaded', () => {
  const normalizar = (valor) => String(valor || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLocaleLowerCase('es-MX')
    .trim();

  const modalCotizacion = document.querySelector('#finanzasModalSeleccionarCotizacion');
  const configuracionIndependiente = modalCotizacion?.querySelector(
    '[data-finanzas-configuracion-independiente]'
  );
  const continuarIndependiente = modalCotizacion?.querySelector(
    '[data-finanzas-continuar-independiente]'
  );
  const emisorSeleccionado = modalCotizacion?.querySelector(
    '[data-finanzas-emisor-seleccionado]'
  );
  const configuracionVinculada = modalCotizacion?.querySelector(
    '[data-finanzas-configuracion-vinculada]'
  );
  const cotizacionVinculada = modalCotizacion?.querySelector(
    '[data-finanzas-cotizacion-vinculada]'
  );
  const continuarVinculada = modalCotizacion?.querySelector(
    '[data-finanzas-continuar-vinculada]'
  );

  document.querySelectorAll('[data-finanzas-seleccionar-emisor]').forEach((form) => {
    const continuar = form.querySelector('[data-finanzas-continuar-emisor]');
    const opciones = [...form.querySelectorAll('input[name="configuracion_emisor"]')];
    if (!continuar) return;

    const actualizar = () => {
      continuar.disabled = !opciones.some((opcion) => opcion.checked);
    };

    form.addEventListener('change', actualizar);
    form.addEventListener('submit', (evento) => {
      const opcion = opciones.find((item) => item.checked);
      if (!opcion || !modalCotizacion || !window.bootstrap?.Modal) return;

      evento.preventDefault();
      configuracionIndependiente.value = opcion.value;
      configuracionVinculada.value = opcion.value;
      continuarIndependiente.disabled = false;
      emisorSeleccionado.textContent = opcion.dataset.emisorEtiqueta || 'Emisor seleccionado';

      const modalEmisor = form.closest('.modal');
      const abrirCotizaciones = () => {
        window.bootstrap.Modal.getOrCreateInstance(modalCotizacion).show();
      };
      if (!modalEmisor) {
        abrirCotizaciones();
        return;
      }
      modalEmisor.addEventListener('hidden.bs.modal', abrirCotizaciones, { once: true });
      window.bootstrap.Modal.getOrCreateInstance(modalEmisor).hide();
    });
    actualizar();
  });

  if (!modalCotizacion) return;

  const items = [...modalCotizacion.querySelectorAll('[data-finanzas-cotizacion-item]')];
  const busqueda = modalCotizacion.querySelector('[data-finanzas-cotizacion-busqueda]');
  const filtroComercial = modalCotizacion.querySelector('[data-finanzas-cotizacion-estado]');
  const filtroEvaluacion = modalCotizacion.querySelector('[data-finanzas-cotizacion-evaluacion]');
  const vacio = modalCotizacion.querySelector('[data-finanzas-cotizacion-vacio]');
  const estado = modalCotizacion.querySelector('[data-finanzas-cotizacion-status]');
  const radios = [...modalCotizacion.querySelectorAll('input[name="cotizacion_seleccionada"]')];

  const actualizarVinculacion = () => {
    const seleccion = radios.find((radio) => radio.checked && !radio.disabled);
    if (cotizacionVinculada) cotizacionVinculada.value = seleccion?.value || '';
    if (continuarVinculada) {
      continuarVinculada.disabled = !seleccion || !configuracionVinculada?.value;
    }
  };

  const filtrar = () => {
    const terminos = normalizar(busqueda?.value).split(/\s+/).filter(Boolean);
    const comercial = filtroComercial?.value || '';
    const evaluacion = filtroEvaluacion?.value || '';
    let visibles = 0;

    items.forEach((item) => {
      const indice = normalizar(item.dataset.search);
      const coincideTexto = terminos.every((termino) => indice.includes(termino));
      const coincideComercial = !comercial || item.dataset.comercial === comercial;
      const coincideEvaluacion = !evaluacion || item.dataset.evaluacion === evaluacion;
      const visible = coincideTexto && coincideComercial && coincideEvaluacion;
      item.hidden = !visible;
      if (visible) visibles += 1;
    });

    if (vacio) vacio.hidden = items.length === 0 || visibles > 0;
    if (estado) {
      estado.textContent = visibles === 1
        ? '1 cotización visible.'
        : `${visibles} cotizaciones visibles.`;
    }
  };

  busqueda?.addEventListener('input', filtrar);
  filtroComercial?.addEventListener('change', filtrar);
  filtroEvaluacion?.addEventListener('change', filtrar);
  radios.forEach((radio) => radio.addEventListener('change', actualizarVinculacion));
  filtrar();
  actualizarVinculacion();

  modalCotizacion.querySelector('[data-finanzas-volver-emisores]')?.addEventListener(
    'click',
    () => {
      if (!window.bootstrap?.Modal) return;
      const modalEmisor = document.querySelector('#finanzasModalNuevoEmisor');
      if (!modalEmisor) return;
      modalCotizacion.addEventListener(
        'hidden.bs.modal',
        () => window.bootstrap.Modal.getOrCreateInstance(modalEmisor).show(),
        { once: true }
      );
      window.bootstrap.Modal.getOrCreateInstance(modalCotizacion).hide();
    }
  );
});
