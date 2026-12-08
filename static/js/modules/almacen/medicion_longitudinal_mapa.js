(() => {
    'use strict';
    const modal = document.getElementById('mapaRackModal');
    const rows = document.querySelector('[data-long-map-root]') || document.getElementById('medicion-filas');
    const data = document.getElementById('long-map-data');
    if (!modal?.hasAttribute('data-long-map') || !rows || !data) return;
    const byId = id => document.getElementById(id);
    const warehouse = byId('long-map-warehouse');
    const search = byId('long-map-search');
    const list = byId('long-map-list');
    const status = byId('long-map-status');
    const confirm = byId('long-map-confirm');
    const panel = byId('mapaRackSelector');
    const spaces = byId('mapaRackEspacios');
    const zoneLabel = byId('mapaRackZonaSeleccionada');
    let locations;
    try { locations = JSON.parse(data.textContent); }
    catch { locations = []; }
    if (!Array.isArray(locations)) locations = [];
    const canvases = [...modal.querySelectorAll('[data-mapa-lienzo]')];
    let target = null, opener = null, pending = null, activeZone = '', activeFace = null;
    const normalize = v => String(v ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    const validTarget = () => target && target.isConnected && rows.contains(target) && !target.closest('.medicion-fila')?.querySelector('[name$="-DELETE"]')?.checked;
    const allowed = item => validTarget() && [...target.options].some(o => o.value === String(item.id) && !o.disabled);
    const eligible = () => locations.filter(allowed);
    const currentWarehouse = () => eligible().filter(item => String(item.almacen_id) === warehouse.value);
    const button = (label, className, handler) => {
        const el = document.createElement('button');
        el.type = 'button'; el.className = className; el.textContent = label;
        el.addEventListener('click', handler);
        return el;
    };
    const option = (value, label) => new Option(label, String(value));
    function resetZones() {
        activeZone = ''; activeFace = null;
        panel.hidden = true; spaces.replaceChildren();
        spaces.classList.remove('is-zigzag');
        modal.querySelectorAll('.mapa-zona').forEach(zone => zone.classList.remove('is-active'));
    }
    function setPending(item) {
        pending = item && allowed(item) && String(item.almacen_id) === warehouse.value ? item : null;
        confirm.disabled = !pending;
        byId('mapaRackUbicacion').textContent = pending?.etiqueta || '—';
        if (pending && [...list.options].some(o => o.value === String(pending.id))) list.value = String(pending.id);
        else list.value = '';
        spaces.querySelectorAll('[data-long-location]').forEach(el => {
            const selected = el.dataset.longLocation === String(pending?.id);
            el.classList.toggle('is-selected', selected); el.setAttribute('aria-pressed', String(selected));
        });
    }
    function renderList() {
        const terms = normalize(search.value).trim().split(/\s+/).filter(Boolean);
        const matches = currentWarehouse().filter(item => {
            const text = normalize([item.nombre, item.codigo, item.etiqueta, item.rack, item.cara_etiqueta, `espacio ${item.espacio ?? ''}`, `nivel ${item.nivel ?? ''}`].join(' '));
            return terms.every(term => text.includes(term));
        });
        list.replaceChildren(option('', matches.length ? 'Seleccionar ubicación física' : 'Sin coincidencias'));
        for (const item of matches) list.add(option(item.id, item.etiqueta));
        list.disabled = !matches.length;
        if (pending && matches.some(i => i.id === pending.id)) list.value = String(pending.id);
        else if (pending) setPending(null);
        status.textContent = `${matches.length} ubicaciones disponibles en el listado. Selecciona una posición en el mapa o en la lista.`;
    }
    function renderWarehouse() {
        resetZones(); setPending(null); search.value = '';
        const items = currentWarehouse();
        const map = items.find(i => i.mapa && canvases.some(c => c.dataset.mapaLienzo === i.mapa))?.mapa || '';
        byId('mapaRackAlmacen').textContent = items[0]?.almacen || 'Selecciona un almacén';
        byId('mapaRackDestino').textContent = '—';
        for (const canvas of canvases) {
            canvas.hidden = canvas.dataset.mapaLienzo !== map;
            for (const zone of canvas.querySelectorAll('.mapa-zona')) {
                const enabled = !canvas.hidden && items.some(i => i.mapa === map && i.zona === zone.dataset.zona);
                zone.setAttribute('aria-disabled', String(!enabled));
                zone.tabIndex = enabled ? 0 : -1;
                if (zone.tagName !== 'BUTTON') zone.setAttribute('role', 'button');
                zone.setAttribute('aria-label', `Seleccionar ${zone.dataset.zona.replaceAll('-', ' ')}`);
                if (zone.tagName === 'BUTTON') zone.disabled = !enabled;
            }
        }
        renderList();
        if (!map) status.textContent = items.length ? 'Este almacén no tiene plano disponible. Selecciona una ubicación por listado.' : 'No hay ubicaciones disponibles. Selecciona un almacén.';
    }
    function showZone(zone, face = null) {
        const canvas = zone.closest('[data-mapa-lienzo]');
        if (!canvas || canvas.hidden || zone.getAttribute('aria-disabled') === 'true') return;
        activeZone = zone.dataset.zona; activeFace = face;
        const items = currentWarehouse().filter(i => i.mapa === canvas.dataset.mapaLienzo && i.zona === activeZone);
        const order = { '': 0, FRENTE: 1, TRASERO: 2, LATERAL: 3 };
        items.sort((a,b) => (order[a.cara] ?? 4)-(order[b.cara] ?? 4) || (a.espacio || 0)-(b.espacio || 0) || (a.nivel || 0)-(b.nivel || 0) || a.nombre.localeCompare(b.nombre,'es'));
        modal.querySelectorAll('.mapa-zona').forEach(el => el.classList.toggle('is-active', el === zone));
        panel.hidden = false; spaces.replaceChildren();
        spaces.classList.toggle('is-zigzag', canvas.dataset.mapaLienzo === 'PRINCIPAL' && activeZone === 'RACK-R');
        zoneLabel.textContent = items[0]?.rack || activeZone.replaceAll('-', ' ');
        byId('mapaRackDestino').textContent = zoneLabel.textContent;
        if (pending && (pending.zona !== activeZone || pending.mapa !== canvas.dataset.mapaLienzo || (face !== null && (pending.cara || '') !== face))) setPending(null);
        const faces = [...new Set(items.map(i => i.cara || ''))];
        if (face === null && (faces.length > 1 || faces[0])) {
            const group = document.createElement('div'); group.className = 'mapa-rack-caras';
            for (const value of faces) group.append(button(items.find(i => (i.cara || '') === value)?.cara_etiqueta || 'Sin orientación','btn btn-outline-primary',() => { search.value=''; renderList(); showZone(zone,value); }));
            spaces.append(group);
            return;
        }
        if (faces.some(Boolean) || faces.length > 1) spaces.append(button('Cambiar cara','btn btn-sm btn-outline-secondary',() => showZone(zone)));
        for (const item of items.filter(i => face === null || (i.cara || '') === face)) {
            const label = [item.cara_etiqueta, item.espacio ? `Espacio ${item.espacio}` : '', item.nivel ? `Nivel ${item.nivel}` : ''].filter(Boolean).join(' · ') || item.nombre;
            const el = button(label, 'mapa-rack-espacio', () => { search.value = ''; renderList(); setPending(item); });
            el.dataset.longLocation = String(item.id); el.title = item.etiqueta;
            el.classList.toggle('is-selected', item.id === pending?.id);
            el.setAttribute('aria-pressed', String(item.id === pending?.id));
            spaces.append(el);
        }
    }
    function close() {
        modal.classList.remove('is-open'); modal.setAttribute('aria-hidden','true');
        document.body.classList.remove('mapa-rack-bloqueado');
        const focus = opener; target = opener = pending = null;
        resetZones(); confirm.disabled = true;
        if (focus?.isConnected && !focus.closest('.medicion-fila')?.hidden) focus.focus();
        else document.getElementById('medicion-agregar')?.focus();
    }
    function open(trigger) {
        const row = trigger.closest('.medicion-fila, .long-location-row');
        target = row?.querySelector('select[name$="-ubicacion"]'); opener = trigger;
        if (!validTarget()) { target = opener = null; return; }
        const items = eligible(); const previous = items.find(i => String(i.id) === target.value);
        const warehouses = new Map(items.map(i => [String(i.almacen_id), i.almacen]));
        warehouse.replaceChildren(option('', 'Seleccionar almacén'));
        for (const [id,label] of warehouses) warehouse.add(option(id,label));
        warehouse.value = previous ? String(previous.almacen_id) : warehouses.size === 1 ? [...warehouses.keys()][0] : '';
        byId('mapaRackProducto').textContent = document.querySelector('.producto-ficha-meta span:last-child')?.textContent || 'Material medido';
        const metres = row.querySelector('[name$="-metraje"]')?.value.trim();
        byId('mapaRackCantidad').textContent = metres ? `${metres} m` : '—';
        renderWarehouse();
        if (previous) {
            setPending(previous);
            const canvas = canvases.find(c => !c.hidden && c.dataset.mapaLienzo === previous.mapa);
            const zone = [...(canvas?.querySelectorAll('.mapa-zona') || [])].find(el => el.dataset.zona === previous.zona);
            if (zone) showZone(zone, previous.cara || null);
        }
        modal.classList.add('is-open'); modal.setAttribute('aria-hidden','false');
        document.body.classList.add('mapa-rack-bloqueado'); warehouse.focus();
    }
    rows.addEventListener('click', event => {
        const trigger = event.target.closest('.long-map-open');
        if (trigger && rows.contains(trigger)) open(trigger);
    });
    warehouse.addEventListener('change', renderWarehouse);
    search.addEventListener('input', renderList);
    list.addEventListener('change', () => {
        resetZones();
        const item = currentWarehouse().find(i => String(i.id) === list.value);
        setPending(item);
        byId('mapaRackDestino').textContent = item?.rack || item?.zona || '—';
        if (item) {
            const canvas = canvases.find(c => !c.hidden && c.dataset.mapaLienzo === item.mapa);
            const zone = [...(canvas?.querySelectorAll('.mapa-zona') || [])].find(el => el.dataset.zona === item.zona);
            if (zone) showZone(zone, item.cara || null);
        }
    });
    modal.addEventListener('click', event => {
        if (event.target === modal || event.target.closest('.js-cerrar-mapa-rack')) { close(); return; }
        const zone = event.target.closest('.mapa-zona');
        if (zone) { search.value = ''; renderList(); showZone(zone); }
    });
    modal.addEventListener('keydown', event => {
        const zone = event.target.closest('.mapa-zona');
        if (zone && zone.tagName !== 'BUTTON' && ['Enter',' '].includes(event.key)) { event.preventDefault(); zone.click(); }
        if (event.key === 'Tab') {
            const focusables = [...modal.querySelectorAll('button, select, input, [tabindex="0"]')].filter(el => !el.disabled && el.tabIndex >= 0 && el.getClientRects().length && el.getAttribute('aria-disabled') !== 'true');
            if (!focusables.length) return;
            const first=focusables[0], last=focusables[focusables.length-1];
            if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
            else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
        }
    });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && modal.classList.contains('is-open')) { event.preventDefault(); close(); }
    });
    confirm.addEventListener('click', () => {
        if (!pending || !allowed(pending) || !validTarget()) { close(); return; }
        target.value = String(pending.id);
        target.dispatchEvent(new Event('change', {bubbles:true}));
        close();
    });
    // Invalida una selección si se elimina la fila mientras el diálogo está abierto.
    new MutationObserver(() => { if (target && !validTarget()) close(); }).observe(rows,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden']});
})();
