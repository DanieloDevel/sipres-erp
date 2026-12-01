/* Filtros exclusivos de Dirección / Programación de servicios.
   No modifica fechas, asignaciones ni estados: solo filtra filas renderizadas. */
(function () {
  'use strict';

  // WorkTabs puede cargar nuevamente el script; evitar duplicar escuchas globales.
  if (window.__sipresProgramacionServiciosUI2) return;
  window.__sipresProgramacionServiciosUI2 = true;

  function normalizar(texto) {
    return String(texto || '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLocaleLowerCase('es-MX');
  }

  function filtro(root, nombre) {
    return root.querySelector('[data-programacion-filtro="' + nombre + '"]');
  }

  function aplicar(root) {
    const filas = Array.from(root.querySelectorAll('[data-programacion-fila]'));
    const busqueda = normalizar(root.querySelector('[data-programacion-buscar]')?.value).trim();
    const programada = filtro(root, 'programada')?.value || '';
    const tipo = filtro(root, 'tipo')?.value || '';
    const estado = filtro(root, 'estado')?.value || '';
    const desde = filtro(root, 'desde')?.value || '';
    const hasta = filtro(root, 'hasta')?.value || '';
    let visibles = 0;

    filas.forEach(function (fila) {
      const fecha = fila.dataset.fecha || '';
      const coincide = (!busqueda || normalizar(fila.textContent).includes(busqueda))
        && (!programada || fila.dataset.programada === programada)
        && (!tipo || fila.dataset.tipo === tipo)
        && (!estado || fila.dataset.estado === estado)
        && (!desde || (fecha && fecha >= desde))
        && (!hasta || (fecha && fecha <= hasta));
      fila.hidden = !coincide;
      if (coincide) visibles++;
    });

    const contador = root.querySelector('[data-programacion-contador]');
    if (contador) contador.textContent = visibles + ' de ' + filas.length + ' visibles';
    const sinResultados = root.querySelector('[data-programacion-sin-resultados]');
    if (sinResultados) sinResultados.hidden = filas.length === 0 || visibles > 0;
    const dot = root.querySelector('[data-programacion-filter-dot]');
    if (dot) dot.hidden = !(programada || tipo || estado || desde || hasta);
  }

  document.addEventListener('input', function (event) {
    if (!event.target.matches('[data-programacion-buscar]')) return;
    const root = event.target.closest('[data-programacion-root]');
    if (root) aplicar(root);
  });

  document.addEventListener('click', function (event) {
    const botonAplicar = event.target.closest('[data-programacion-aplicar]');
    const botonLimpiar = event.target.closest('[data-programacion-limpiar]');
    if (!botonAplicar && !botonLimpiar) return;
    const root = event.target.closest('[data-programacion-root]');
    if (!root) return;
    if (botonLimpiar) {
      root.querySelectorAll('[data-programacion-filtro]').forEach(function (campo) { campo.value = ''; });
    }
    aplicar(root);
  });

  function inicializar() {
    document.querySelectorAll('[data-programacion-root]').forEach(aplicar);
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', inicializar, { once: true });
  } else {
    inicializar();
  }
})();
