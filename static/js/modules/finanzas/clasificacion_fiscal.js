document.addEventListener('DOMContentLoaded', () => {
  const normalize = (value) => String(value || '')
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('es-MX');

  const listSearch = document.querySelector('[data-fiscal-list-search]');
  const listRows = [...document.querySelectorAll('[data-fiscal-list-row]')];
  const listEmpty = document.querySelector('[data-fiscal-list-empty]');
  const listCount = document.querySelector('[data-fiscal-list-count]');
  const filterList = () => {
    const tokens = normalize(listSearch?.value).split(/\s+/).filter(Boolean);
    let visible = 0;
    listRows.forEach((row) => {
      const match = tokens.every((token) => normalize(row.dataset.search).includes(token));
      row.hidden = !match;
      if (match) visible += 1;
    });
    if (listEmpty) listEmpty.hidden = listRows.length === 0 || visible > 0;
    if (listCount) listCount.textContent = `${visible} visibles`;
  };
  listSearch?.addEventListener('input', filterList);
  filterList();

  const partSearch = document.querySelector('[data-fiscal-part-search]');
  const partFilter = document.querySelector('[data-fiscal-completion-filter]');
  const partRows = [...document.querySelectorAll('[data-fiscal-part-row]')];
  const filterParts = () => {
    const tokens = normalize(partSearch?.value).split(/\s+/).filter(Boolean);
    const status = partFilter?.value || '';
    partRows.forEach((row) => {
      const textMatch = tokens.every((token) => normalize(row.dataset.search).includes(token));
      const statusMatch = !status || row.dataset.completa === status;
      row.hidden = !(textMatch && statusMatch);
    });
  };
  partSearch?.addEventListener('input', filterParts);
  partFilter?.addEventListener('change', filterParts);
  document.querySelector('[data-fiscal-filter-clear]')?.addEventListener('click', () => {
    if (partFilter) partFilter.value = '';
    filterParts();
  });

  const root = document.querySelector('[data-catalog-search-url]');
  const endpoint = root?.dataset.catalogSearchUrl;
  document.querySelectorAll('[data-fiscal-picker]').forEach((picker) => {
    const search = picker.querySelector('input[type="search"]');
    const hidden = [...picker.querySelectorAll('input[type="hidden"]')];
    const results = picker.querySelector('.finanzas-fiscal-picker__results');
    let timer;
    let controller;
    let sequence = 0;
    if (!search || hidden.length < 2 || !results || !endpoint) return;

    const clearSelection = () => {
      hidden[0].value = '';
      hidden[1].value = '';
    };
    search.addEventListener('input', () => {
      clearSelection();
      window.clearTimeout(timer);
      const term = search.value.trim();
      if (term.length < 2) {
        results.hidden = true;
        results.replaceChildren();
        return;
      }
      timer = window.setTimeout(async () => {
        controller?.abort();
        controller = new AbortController();
        const current = ++sequence;
        const url = new URL(endpoint, window.location.origin);
        url.searchParams.set('tipo', picker.dataset.tipo || '');
        url.searchParams.set('q', term);
        try {
          const response = await fetch(url, {
            credentials: 'same-origin', signal: controller.signal,
            headers: { Accept: 'application/json' },
          });
          if (!response.ok) throw new Error('No fue posible consultar el catálogo.');
          const payload = await response.json();
          if (current !== sequence) return;
          results.replaceChildren();
          (payload.results || []).forEach((item) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'finanzas-fiscal-picker__option';
            const title = document.createElement('strong');
            title.textContent = item.clave;
            const description = document.createElement('span');
            description.textContent = item.descripcion;
            const source = document.createElement('small');
            source.textContent = `Fuente: ${item.version}`;
            button.append(title, description, source);
            button.addEventListener('click', () => {
              search.value = `${item.clave} — ${item.descripcion}`;
              hidden[0].value = item.id;
              hidden[1].value = item.lote_id;
              results.hidden = true;
              results.replaceChildren();
            });
            results.append(button);
          });
          if (!(payload.results || []).length) {
            const empty = document.createElement('p');
            empty.textContent = 'No hay claves activas con procedencia oficial aprobada.';
            results.append(empty);
          }
          results.hidden = false;
        } catch (error) {
          if (error.name !== 'AbortError') {
            results.replaceChildren();
            const message = document.createElement('p');
            message.textContent = error.message;
            results.append(message);
            results.hidden = false;
          }
        }
      }, 250);
    });
    search.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        results.hidden = true;
        search.focus();
      }
    });
  });
});
