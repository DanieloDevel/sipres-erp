/* SiPREs · Abastecimiento interno: filtro local, sin peticiones por tecla.
   Enter conserva el GET global que ya implementa Django. */
(function () {
  'use strict';

  function normalize(value) {
    return String(value || '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLocaleLowerCase('es')
      .trim()
      .replace(/\s+/g, ' ');
  }

  function setup() {
    const page = document.getElementById('entregasInternasPage');
    if (!page || page.dataset.searchReady === '1') return;
    page.dataset.searchReady = '1';

    const input = document.getElementById('entregaInternaSearch');
    const count = document.getElementById('entregaInternaVisibleCount');
    const empty = document.getElementById('entregaInternaEmptyLocal');
    const rows = Array.from(page.querySelectorAll('.entrega-interna-row'));
    if (!input || !count || !empty) return;

    const hayPalabras = value => normalize(value).split(' ').filter(Boolean);

    function filter() {
      const words = hayPalabras(input.value);
      let visible = 0;
      for (const row of rows) {
        const haystack = normalize(row.getAttribute('data-entrega-search') || row.textContent);
        const show = words.every(word => haystack.includes(word));
        row.hidden = !show;
        if (show) visible += 1;
      }
      empty.hidden = (visible !== 0 || rows.length === 0);
      count.textContent = visible + ' visibles';
    }

    input.addEventListener('input', filter);
    filter();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setup, { once: true });
  else setup();
})();
