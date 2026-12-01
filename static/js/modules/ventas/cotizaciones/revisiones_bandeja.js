(function () {
  'use strict';
  const normalize = (text) => String(text || '')
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

  function initialize(root) {
    if (root.dataset.revisionesInicializadas === '1') return;
    root.dataset.revisionesInicializadas = '1';
    const input = root.querySelector('[data-revisiones-busqueda]');
    const rows = Array.from(root.querySelectorAll('[data-revisiones-fila]'));
    const counter = root.querySelector('[data-revisiones-contador]');
    const empty = root.querySelector('[data-revisiones-sin-resultados]');
    if (!input || !counter) return;
    const search = () => {
      const query = normalize(input.value);
      let shown = 0;
      rows.forEach((row) => {
        const visible = !query || normalize(row.textContent).includes(query);
        row.hidden = !visible;
        if (visible) shown += 1;
      });
      counter.textContent = shown + ' visibles';
      if (empty) empty.hidden = shown !== 0 || rows.length === 0 || query === '';
    };
    input.addEventListener('input', search);
    search();
  }
  document.querySelectorAll('[data-revisiones-cot-page]').forEach(initialize);
})();
