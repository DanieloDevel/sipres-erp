/* SiPREs UI 2.0 · Presentación de devoluciones (sin operaciones de backend).
   La tabla y los diálogos se construyen a partir de las tarjetas Django existentes.
   NO se clonan campos de captura: cada partida original se mueve temporalmente al
   diálogo y se devuelve al mismo formulario con sus valores/archivos intactos. */
(function () {
  'use strict';
  function init() {
    const page = document.querySelector('.devolucion-page');
    const form = document.getElementById('formDevolucion');
    const list = form && form.querySelector('.devolucion-lista');
    if (!page || !form || !list || page.dataset.devolucionUi2 === '1' || typeof HTMLDialogElement === 'undefined') return;
    const items = Array.from(list.children).filter(n => n.matches && n.matches('.devolucion-item'));
    if (!items.length) return;

    const E = (tag, cls, text) => {
      const x = document.createElement(tag);
      if (cls) x.className = cls;
      if (text !== undefined && text !== null) x.textContent = String(text);
      return x;
    };
    const kv = (parent, tag, cls, text) => parent.appendChild(E(tag, cls, text));
    const formatCell = (value, unit, label) => {
      const wrap = E('span', 'dv-u2-measure');
      kv(wrap, 'strong', '', value || '0.00');
      if (unit) kv(wrap, 'small', '', unit);
      wrap.setAttribute('aria-label', `${label}: ${value || '0.00'} ${unit || ''}`);
      return wrap;
    };

    const panel = E('section', 'dv-u2-panel');
    const panelHead = E('div', 'dv-u2-panel-head');
    const panelTitle = E('div');
    kv(panelTitle, 'strong', '', 'Partidas para conciliar');
    kv(panelTitle, 'small', '', 'Consulta cada partida, registra el destino del material y guarda los avances desde esta misma pantalla.');
    panelHead.appendChild(panelTitle);
    const visibleBadge = kv(panelHead, 'span', 'dv-u2-count', '');
    panel.appendChild(panelHead);

    const tools = E('div', 'dv-u2-tools');
    const search = E('input', 'form-control dv-u2-search');
    search.type = 'search'; search.autocomplete = 'off';
    search.placeholder = 'Buscar partida, material o tipo…';
    search.setAttribute('aria-label', 'Buscar partidas para devolución');
    const filterButton = E('button', 'btn btn-outline-primary dv-u2-filter-btn', '⚑ Filtros');
    filterButton.type = 'button';
    tools.append(search, filterButton);
    const editHint = E('span', 'dv-u2-hint', 'Las cantidades se capturan en Revisar. No se guardan hasta pulsar Guardar avance o Confirmar regreso.');
    panel.appendChild(tools);
    panel.appendChild(editHint);

    const wrap = E('div', 'dv-u2-table-scroll');
    const table = E('table', 'dv-u2-table');
    const head = E('thead');
    const headings = ['#', 'Material', 'Tipo', 'Entregado', 'Regresó', 'Utilizado', 'Pendiente', 'Estado', 'Acciones'];
    const trh = E('tr');
    headings.forEach(x => kv(trh, 'th', '', x));
    head.appendChild(trh); table.appendChild(head);
    const tbody = E('tbody');
    table.appendChild(tbody); wrap.appendChild(table); panel.appendChild(wrap);
    const noResults = E('div', 'dv-u2-empty', 'No hay partidas que coincidan con la búsqueda o los filtros.');
    noResults.hidden = true; panel.appendChild(noResults);

    const modal = E('dialog', 'dv-u2-dialog');
    modal.setAttribute('aria-label', 'Conciliación de partida');
    const mhead = E('header', 'dv-u2-dialog-header');
    const mtitle = E('div', 'dv-u2-dialog-title');
    kv(mtitle, 'small', '', 'ALMACÉN · CONCILIACIÓN POR PARTIDA');
    const nameTitle = kv(mtitle, 'strong', '', '');
    const mclose = E('button', 'dv-u2-close', '×');
    mclose.type = 'button'; mclose.setAttribute('aria-label', 'Cerrar revisión de partida');
    mhead.append(mtitle, mclose);
    const mbody = E('div', 'dv-u2-dialog-body');
    const mfoot = E('footer', 'dv-u2-dialog-foot');
    kv(mfoot, 'span', '', 'La captura se conserva en el formulario hasta que guardes el avance.');
    const doneBtn = E('button', 'btn btn-primary', 'Volver a las partidas');
    doneBtn.type = 'button'; mfoot.appendChild(doneBtn);
    modal.append(mhead, mbody, mfoot);

    const filters = E('dialog', 'dv-u2-filter-dialog');
    filters.setAttribute('aria-label', 'Filtrar partidas');
    const fhead = E('header', 'dv-u2-filter-head');
    kv(fhead, 'strong', '', 'Filtros de partidas');
    const fclose = E('button', 'dv-u2-close', '×'); fclose.type = 'button'; fclose.setAttribute('aria-label', 'Cerrar filtros');
    fhead.appendChild(fclose);
    const fbody = E('div', 'dv-u2-filter-body');
    const typeLabel = E('label', '', 'Tipo de material');
    const typeSelect = E('select', 'form-select');
    [['all', 'Todos'], ['consumible', 'Materiales / consumibles'], ['retornable', 'Herramientas / retornables']].forEach(([v, t]) => {
      const opt = E('option', '', t); opt.value = v; typeSelect.appendChild(opt);
    });
    typeLabel.appendChild(typeSelect);
    const statusLabel = E('label', '', 'Estado de conciliación');
    const statusSelect = E('select', 'form-select');
    [['all', 'Todos'], ['pending', 'Pendientes'], ['resolved', 'Sin pendiente'], ['draft', 'Con captura sin guardar']].forEach(([v, t]) => {
      const opt = E('option', '', t); opt.value = v; statusSelect.appendChild(opt);
    });
    statusLabel.appendChild(statusSelect);
    fbody.append(typeLabel, statusLabel);
    const ffoot = E('footer', 'dv-u2-filter-foot');
    const clear = E('button', 'btn btn-outline-secondary', 'Limpiar'); clear.type = 'button';
    const apply = E('button', 'btn btn-primary', 'Aplicar filtros'); apply.type = 'button';
    ffoot.append(clear, apply); filters.append(fhead, fbody, ffoot);

    // Todos los controles de conciliación permanecen en el formulario original.
    const placeholders = new Map();
    const rows = [];
    let current = null;
    let lastTrigger = null;
    const parseFloatSafe = x => {
      const n = Number.parseFloat(String(x || '0').replace(',', '.'));
      return Number.isFinite(n) ? n : 0;
    };
    const isDraft = item => Array.from(item.querySelectorAll('.devolucion-cantidad-destino')).some(input => parseFloatSafe(input.value) > 0);

    items.forEach((item, i) => {
      const placeholder = document.createComment(`SiPREs UI2 partida ${i + 1}`);
      item.before(placeholder); placeholders.set(item, placeholder);
      const title = item.querySelector('.devolucion-item-header h3')?.textContent.trim() || `Partida ${i + 1}`;
      const isReturnable = item.dataset.retornable === '1';
      const resolved = item.classList.contains('devolucion-item-resuelto');
      const measures = Array.from(item.querySelectorAll('.devolucion-cantidades > div')).map(x => ({
        v: x.querySelector('strong')?.textContent.trim() || '0.00',
        u: x.querySelector('small')?.textContent.trim().split(' · ')[0] || '',
      }));
      const measure = idx => measures[idx] || {v: '0.00', u: ''};
      const tr = E('tr');
      const cells = headings.map(() => E('td'));
      kv(cells[0], 'b', 'dv-u2-num', String(i + 1));
      const product = E('div', 'dv-u2-product');
      const referenceImage = item.querySelector('.devolucion-comparacion .devolucion-foto-box img[src]');
      if (referenceImage) {
        const im = E('img', 'dv-u2-thumb'); im.src = referenceImage.getAttribute('src');
        im.alt = title; im.loading = 'lazy'; product.appendChild(im);
      } else {
        const icon = E('span', 'dv-u2-thumb dv-u2-thumb-empty', '▣'); icon.setAttribute('aria-hidden', 'true'); product.appendChild(icon);
      }
      const productText = E('div'); kv(productText, 'strong', '', title);
      kv(productText, 'small', '', isReturnable ? 'Retorno obligatorio' : 'Uso / retorno según consumo');
      product.appendChild(productText); cells[1].appendChild(product);
      kv(cells[2], 'span', isReturnable ? 'dv-u2-kind returnable' : 'dv-u2-kind', isReturnable ? 'Retornable' : 'Consumible');
      [0, 1, 2, 4].forEach((j, pos) => cells[[3, 4, 5, 6][pos]].appendChild(formatCell(measure(j).v, measure(j).u, headings[[3,4,5,6][pos]])));
      const status = E('span', 'dv-u2-state'); cells[7].appendChild(status);
      const action = E('button', 'btn btn-outline-primary btn-sm', resolved ? 'Consultar' : 'Conciliar');
      action.type = 'button'; action.setAttribute('aria-label', `${resolved ? 'Consultar' : 'Conciliar'} partida ${i+1}: ${title}`);
      cells[8].appendChild(action);
      cells.forEach(c => tr.appendChild(c)); tbody.appendChild(tr);
      const data = {item, tr, title, isReturnable, resolved, status, action};
      rows.push(data);
      action.addEventListener('click', () => openItem(data, action));
      item.querySelectorAll('.devolucion-cantidad-destino').forEach(inp => {
        inp.addEventListener('input', () => { updateStatus(data); applyFilters(); });
        inp.addEventListener('change', () => { updateStatus(data); applyFilters(); });
      });
      updateStatus(data);
    });

    function updateStatus(data) {
      const draft = isDraft(data.item);
      data.status.className = 'dv-u2-state ' + (data.resolved ? 'resolved' : draft ? 'draft' : 'pending');
      data.status.textContent = data.resolved ? 'Conciliada' : draft ? 'Sin guardar' : 'Pendiente';
      data.tr.classList.toggle('dv-u2-staged', draft && !data.resolved);
    }
    function openItem(data, trigger) {
      if (current) closeItem();
      current = data; lastTrigger = trigger;
      nameTitle.textContent = `Partida ${rows.indexOf(data) + 1} · ${data.title}`;
      mbody.appendChild(data.item);
      try { modal.showModal(); } catch (err) {
        placeholders.get(data.item).after(data.item);
        current = null;
        throw err;
      }
      mbody.scrollTop = 0;
    }
    function closeItem() { if (modal.open) modal.close(); else restoreItem(); }
    function restoreItem() {
      if (!current) return;
      const data = current;
      placeholders.get(data.item).after(data.item);
      current = null;
      updateStatus(data);
      applyFilters();
      if (lastTrigger && lastTrigger.isConnected) lastTrigger.focus();
      lastTrigger = null;
    }
    modal.addEventListener('close', restoreItem);
    mclose.addEventListener('click', closeItem);
    doneBtn.addEventListener('click', closeItem);

    // Enter en los campos de una sola línea de la partida significa "volver a las
    // partidas". Sin este control, el navegador intenta enviar el formulario
    // principal (y dispara validaciones de fotografías antes de tiempo).
    // Nunca interceptar Enter en un textarea: permite escribir saltos de línea.
    modal.addEventListener('keydown', event => {
      if (event.key !== 'Enter' || event.isComposing || !modal.open || !current) return;
      const target = event.target;
      if (!(target instanceof Element) || !target.closest('.devolucion-item')) return;
      if (!target.matches('input[type="number"], input[type="text"], input[type="search"], input:not([type])')) return;
      event.preventDefault();
      event.stopPropagation();
      closeItem();
    }, true);
    // El formulario conserva su validación nativa; abrir automáticamente una partida con error.
    form.addEventListener('invalid', event => {
      const item = event.target.closest('.devolucion-item');
      if (!item || (current && current.item === item)) return;
      const data = rows.find(x => x.item === item);
      if (data) openItem(data, data.action);
    }, true);

    function applyFilters() {
      const q = search.value.toLocaleLowerCase('es').trim();
      let visible = 0;
      rows.forEach(d => {
        const draft = isDraft(d.item);
        const typeOk = typeSelect.value === 'all' || (typeSelect.value === 'retornable' ? d.isReturnable : !d.isReturnable);
        const stateOk = statusSelect.value === 'all' ||
          (statusSelect.value === 'resolved' && d.resolved) ||
          (statusSelect.value === 'pending' && !d.resolved) ||
          (statusSelect.value === 'draft' && draft && !d.resolved);
        const match = d.title.toLocaleLowerCase('es').includes(q) || String(rows.indexOf(d) + 1).includes(q) ||
          (d.isReturnable ? 'herramienta retornable' : 'material consumible').includes(q);
        const show = typeOk && stateOk && match;
        d.tr.hidden = !show;
        if (show) visible++;
      });
      visibleBadge.textContent = `${visible} de ${rows.length} visibles`;
      noResults.hidden = visible > 0;
    }
    search.addEventListener('input', applyFilters);
    filterButton.addEventListener('click', () => filters.showModal());
    fclose.addEventListener('click', () => filters.close());
    apply.addEventListener('click', () => { applyFilters(); filters.close(); });
    clear.addEventListener('click', () => { typeSelect.value = 'all'; statusSelect.value = 'all'; search.value = ''; applyFilters(); filters.close(); });

    list.before(panel);
    form.insertBefore(modal, list.nextSibling);
    page.appendChild(filters);
    page.dataset.devolucionUi2 = '1';
    page.classList.add('dv-u2-ready');
    applyFilters();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
