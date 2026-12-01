/* SiPREs - Consulta de requisicion RMV: presentacion de solo lectura. */
(function () {
  'use strict';

  function init() {
    document.querySelectorAll('[data-consulta-rmv-ui2]').forEach(function (root) {
      if (root.dataset.consultaInitialized === '1') return;
      root.dataset.consultaInitialized = '1';

      var rows = Array.from(root.querySelectorAll('[data-fila-partida]'));
      var search = root.querySelector('[data-buscar-partida]');
      var type = root.querySelector('[data-filtro-tipo]');
      var notes = root.querySelector('[data-filtro-notas]');
      var clear = root.querySelector('[data-limpiar-filtros]');
      var activeDot = root.querySelector('[data-filtros-activos]');
      var count = root.querySelector('[data-contador-visibles]');
      var empty = root.querySelector('[data-sin-resultados]');
      var active = { type: '', notes: '' };

      function normalize(value) {
        var s = String(value || '').toLowerCase();
        return typeof s.normalize === 'function' ? s.normalize('NFD').replace(/[\u0300-\u036f]/g, '') : s;
      }

      var data = rows.map(function (row) {
        return {
          row: row,
          type: (row.dataset.tipo || '').trim().toUpperCase(),
          notes: row.dataset.notas || 'no',
          search: normalize(row.dataset.busqueda || row.innerText || row.textContent)
        };
      });
      function kpi(selector, n) {
        var target = root.querySelector(selector);
        if (target) target.textContent = String(n);
      }
      kpi('[data-kpi-tipo-material]', data.filter(function (d) { return d.type === 'MATERIAL'; }).length);
      kpi('[data-kpi-tipo-servicio]', data.filter(function (d) { return d.type === 'SERVICIO'; }).length);
      kpi('[data-kpi-observaciones]', data.filter(function (d) { return d.notes === 'si'; }).length);

      function render() {
        var q = normalize(search ? search.value.trim() : '');
        var shown = 0;
        data.forEach(function (d) {
          var visible = (!q || d.search.indexOf(q) !== -1) &&
            (!active.type || d.type === active.type) &&
            (!active.notes || d.notes === active.notes);
          d.row.hidden = !visible;
          if (visible) shown++;
        });
        if (count) count.textContent = shown + ' de ' + data.length + ' visibles';
        if (empty) empty.hidden = shown > 0;
        var on = !!(q || active.type || active.notes);
        if (clear) clear.hidden = !on;
        if (activeDot) activeDot.hidden = !(active.type || active.notes);
      }
      if (search) search.addEventListener('input', render);
      var apply = root.querySelector('[data-aplicar-filtros]');
      if (apply) apply.addEventListener('click', function () {
        active.type = type ? type.value : '';
        active.notes = notes ? notes.value : '';
        render();
        var modal = root.querySelector('#consultaRMVFiltrosModal');
        if (modal && window.bootstrap && window.bootstrap.Modal) {
          var instance = window.bootstrap.Modal.getInstance(modal);
          if (instance) instance.hide();
        }
      });
      function reset() {
        if (type) type.value = '';
        if (notes) notes.value = '';
        active.type = '';
        active.notes = '';
        render();
      }
      var resetModal = root.querySelector('[data-restablecer-modal]');
      if (resetModal) resetModal.addEventListener('click', reset);
      if (clear) clear.addEventListener('click', function () {
        if (search) search.value = '';
        reset();
      });
      var detail = root.querySelector('#consultaRMVDetalleModal');
      root.addEventListener('click', function (event) {
        var button = event.target.closest('[data-abrir-detalle]');
        if (!button || !root.contains(button) || !detail) return;
        function fill(selector, value) {
          var target = detail.querySelector(selector);
          if (target) target.textContent = value || '—';
        }
        fill('[data-detalle-partida]', 'PARTIDA ' + (button.dataset.partida || ''));
        fill('[data-detalle-titulo]', button.dataset.descripcion);
        fill('[data-detalle-tipo]', button.dataset.tipoDetalle);
        fill('[data-detalle-cantidad]', button.dataset.cantidad);
        fill('[data-detalle-unidad]', button.dataset.unidad);
        fill('[data-detalle-observaciones]', button.dataset.observaciones);
        var imageBox = detail.querySelector('[data-detalle-imagen-box]');
        var image = detail.querySelector('[data-detalle-imagen]');
        var src = button.dataset.imagen || '';
        if (image && imageBox) {
          imageBox.hidden = !src;
          if (src) {
            image.src = src;
            image.alt = 'Imagen de ' + (button.dataset.descripcion || 'material');
          } else {
            image.removeAttribute('src');
          }
        }
      });
      render();
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
