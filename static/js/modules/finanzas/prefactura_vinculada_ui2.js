/* Captura de claves fiscales por partida: NO cambia precios ni envía hasta guardar avance. */
document.addEventListener('DOMContentLoaded', () => {
  const root = document.querySelector('[data-editor-vinculado]');
  if (!root) return;
  const form = root.querySelector('[data-form-vinculado]');
  const rows = [...root.querySelectorAll('[data-partida-row]')];
  const backdrop = root.querySelector('[data-dialog-backdrop]');
  const claveInput = root.querySelector('[data-editor-clave]');
  const unidadInput = root.querySelector('[data-editor-unidad]');
  const clue = root.querySelector('[data-clave-ayuda]');
  const unitHelp = root.querySelector('[data-unidad-ayuda]');
  const unidadOpciones = root.querySelector('[data-unidad-sugerencias]');
  let unidadValidada = null;
  let editingRow = null;
  let lastFocus = null;
  let requestKey = 0;
  let requestUnit = 0;
  const normalizar = s => String(s || '').normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('es-MX');

  const recalc = () => {
    let completos = 0;
    rows.forEach(row => {
      const k = row.querySelector('[data-clave-value]').value.trim();
      const u = row.querySelector('[data-unidad-value]').value.trim();
      const valid = /^\d{8}$/.test(k) && /^[A-Z0-9]{1,20}$/.test(u) && row.querySelector('[data-unidad-value]').dataset.unidadElegible === '1';
      if (valid) completos++;
      const badge = row.querySelector('[data-partida-estado]');
      badge.textContent = valid ? 'Capturada' : 'Pendiente';
      badge.classList.toggle('is-filled', valid);
      row.querySelector('[data-clave-label]').textContent = k || '—';
      row.querySelector('[data-unidad-label]').textContent = u || '—';
    });
    const counter = root.querySelector('[data-num-preparadas]');
    if (counter) counter.textContent = String(completos);
  };
  const close = () => {
    backdrop.hidden = true;
    editingRow = null;
    document.body.style.removeProperty('overflow');
    lastFocus?.focus();
  };
  const open = row => {
    editingRow = row;
    lastFocus = document.activeElement;
    claveInput.value = row.querySelector('[data-clave-value]').value;
    unidadInput.value = row.querySelector('[data-unidad-value]').value;
    unidadValidada = null;
    root.querySelector('[data-dialog-partida]').textContent = row.dataset.partida;
    root.querySelector('[data-dialog-concepto]').textContent = row.dataset.nombre;
    root.querySelector('[data-dialog-meta]').textContent =
      `Cantidad comercial: ${row.dataset.cantidad} ${row.dataset.unitComercial} · `+
      `Precio unitario: $${row.dataset.precio} · Importe: $${row.dataset.importe}`;
    clue.textContent = row.dataset.claveDescripcion || 'Escribe una clave de ocho dígitos.';
    unitHelp.textContent = row.querySelector('[data-unidad-sub]').textContent ||
      'La unidad se verificará contra el catálogo fiscal al finalizar.';
    backdrop.hidden = false;
    document.body.style.overflow = 'hidden';
    claveInput.focus();
    buscarClave();
    buscarUnidad(unidadInput.value || row.dataset.unitComercial);
  };
  const apply = () => {
    if (!editingRow) return;
    const clave = claveInput.value.trim();
    const unidad = unidadInput.value.trim().toUpperCase();
    if (clave && !/^\d{8}$/.test(clave)) {
      clue.textContent = 'La clave SAT de producto o servicio debe contener ocho dígitos.';
      claveInput.focus(); return;
    }
    if (unidad && !/^[A-Z0-9]{1,20}$/.test(unidad)) {
      unitHelp.textContent = 'La unidad SAT solo admite letras y números.';
      unidadInput.focus(); return;
    }
    if (unidad && unidadValidada?.clave !== unidad) {
      unitHelp.textContent = 'Selecciona una unidad existente del catálogo SAT. Las abreviaturas no se guardan como códigos.';
      unidadInput.focus(); return;
    }
    editingRow.querySelector('[data-clave-value]').value = clave;
    editingRow.querySelector('[data-unidad-value]').value = unidad;
    editingRow.querySelector('[data-unidad-value]').dataset.unidadElegible = unidad ? '1' : '0';
    editingRow.querySelector('[data-clave-sub]').textContent = clave
      ? (clue.textContent || 'Por validar') : 'Clave SAT pendiente';
    editingRow.querySelector('[data-unidad-sub]').textContent = unidad
      ? (unitHelp.textContent || 'Por validar') : 'Unidad SAT pendiente';
    recalc(); close();
  };
  const buscarClave = async () => {
    const actual = ++requestKey;
    const clave = claveInput.value.trim();
    if (!/^\d{8}$/.test(clave)) {
      clue.textContent = 'Escribe los ocho dígitos para consultar su descripción local.';
      return;
    }
    try {
      const url = new URL(root.dataset.buscarClaveUrl, location.href);
      url.searchParams.set('q', clave);
      url.searchParams.set('origen', 'vinculada');
      const response = await fetch(url, {credentials: 'same-origin'});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (actual !== requestKey) return;
      const exact = (data.results || []).find(x => x.clave === clave);
      if (exact) clue.textContent = `${exact.descripcion} · Existe en catálogo SAT`;
      else if (data.consulta?.clave === clave)
        clue.textContent = `${data.consulta.descripcion} · Existe en catálogo SAT local`;
      else clue.textContent = 'No se encontró una descripción vigente en el catálogo local.';
    } catch (_) { if (actual === requestKey) clue.textContent = 'Consulta temporalmente no disponible; puedes guardar el avance.'; }
  };
  const buscarUnidad = async (consulta = unidadInput.value) => {
    const actual = ++requestUnit;
    const texto = String(consulta || '').trim();
    unidadOpciones.replaceChildren();
    if (!texto) {
      unidadValidada = null;
      unitHelp.textContent = 'Escribe MTS, M, LT, PZA, SERV, o una clave SAT y elige una sugerencia válida.';
      return;
    }
    unitHelp.textContent = 'Buscando en el catálogo de unidades SAT…';
    try {
      const url = new URL(root.dataset.buscarUnidadUrl, location.href);
      url.searchParams.set('q', texto);
      const response = await fetch(url, {credentials:'same-origin'});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (actual !== requestUnit || !editingRow) return;
      const candidatos = [];
      if (data.sugerencia) candidatos.push(data.sugerencia);
      (data.results || []).forEach(item => {
        if (!candidatos.some(x => x.clave === item.clave)) {
          candidatos.push({...item, habilitada: true});
        }
      });
      candidatos.slice(0, 12).forEach(item => {
        if (item.habilitada) {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'finanzas-vinculada__unit-option';
          button.textContent = `${item.clave} — ${item.descripcion}`;
          button.addEventListener('click', () => {
            unidadInput.value = item.clave;
            unidadValidada = {clave:item.clave, descripcion:item.descripcion};
            unitHelp.textContent = `${item.clave} · ${item.descripcion} · Unidad del catálogo SAT`;
            unidadOpciones.replaceChildren();
            unidadInput.focus();
          });
          unidadOpciones.append(button);
        } else {
          const warning = document.createElement('div');
          warning.className = 'finanzas-vinculada__unit-option is-inactive';
          warning.textContent = `${item.clave} — ${item.descripcion} · No elegible en el catálogo fiscal`;
          unidadOpciones.append(warning);
        }
      });
      const exacta = (data.results || []).find(
        item => item.clave === unidadInput.value.trim().toUpperCase()
      );
      unidadValidada = exacta ? {clave: exacta.clave, descripcion: exacta.descripcion} : null;
      if (exacta) {
        unitHelp.textContent = `${exacta.clave} · ${exacta.descripcion} · Unidad del catálogo SAT`;
      } else if (data.sugerencia && !data.sugerencia.habilitada) {
        unitHelp.textContent = 'Equivalencia sugerida, pero la unidad no es elegible en el catálogo fiscal local. Puedes dejarla vacía.';
      } else if (candidatos.length) {
        unitHelp.textContent = 'Selecciona una unidad de la lista para confirmar el código SAT.';
      } else {
        unitHelp.textContent = 'No hay coincidencias en el catálogo. No se aceptan códigos inventados; puedes dejarlo vacío.';
      }
    } catch (_) {
      if (actual === requestUnit) {
        unidadValidada = null;
        unitHelp.textContent = 'No se pudo verificar la unidad con SiPREs. Intenta de nuevo o deja el campo vacío.';
      }
    }
  };
  rows.forEach(row => row.querySelector('[data-editar-partida]')?.addEventListener('click', () => open(row)));
  root.querySelectorAll('[data-cerrar-partida]').forEach(btn => btn.addEventListener('click', close));
  root.querySelector('[data-aplicar-partida]')?.addEventListener('click', apply);
  backdrop.addEventListener('click', event => {if (event.target === backdrop) close();});
  document.addEventListener('keydown', event => {
    if (backdrop.hidden) return;
    if (event.key === 'Escape') {event.preventDefault(); close();}
    if (event.key === 'Enter' && event.target.tagName === 'INPUT') {event.preventDefault(); apply();}
  });
  claveInput.addEventListener('input', buscarClave);
  unidadInput.addEventListener('input', () => { unidadValidada = null; buscarUnidad(); });
  const buscar = root.querySelector('[data-buscar-partida]');
  buscar?.addEventListener('input', () => {
    const q = normalizar(buscar.value);
    let found = 0;
    rows.forEach(row => {
      const hit = normalizar(`${row.dataset.partida} ${row.dataset.nombre} `+
        `${row.querySelector('[data-clave-value]').value}`).includes(q);
      row.hidden = !hit;
      if (hit) found++;
    });
    root.querySelector('[data-vacio-busqueda]').hidden = found !== 0;
  });
  // Confirmación visual; la acción POST sigue siendo accion=finalizar y Django valida todo.
  const confirmBackdrop = root.querySelector('[data-confirmar-backdrop]');
  const confirmOpener = root.querySelector('[data-finalizar-preparacion]');
  let confirmPriorFocus = null;
  let confirmPriorOverflow = '';
  const cerrarConfirmacion = () => {
    if (confirmBackdrop.hidden) return;
    confirmBackdrop.hidden = true;
    document.body.style.overflow = confirmPriorOverflow;
    (confirmPriorFocus && confirmPriorFocus.isConnected ? confirmPriorFocus : confirmOpener).focus();
  };
  confirmOpener?.addEventListener('click', () => {
    if (!backdrop.hidden) return;
    confirmPriorFocus = document.activeElement;
    confirmPriorOverflow = document.body.style.overflow;
    confirmBackdrop.hidden = false;
    document.body.style.overflow = 'hidden';
    root.querySelector('[data-cancelar-finalizacion]')?.focus();
  });
  root.querySelectorAll('[data-cancelar-finalizacion]').forEach(button =>
    button.addEventListener('click', cerrarConfirmacion)
  );
  confirmBackdrop?.addEventListener('click', event => {
    if (event.target === confirmBackdrop) cerrarConfirmacion();
  });
  confirmBackdrop?.addEventListener('keydown', event => {
    if (event.key !== 'Tab') return;
    const buttons = [...confirmBackdrop.querySelectorAll('button:not([disabled])')];
    const first = buttons[0], last = buttons[buttons.length - 1];
    if (!first || !last) return;
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && confirmBackdrop && !confirmBackdrop.hidden) {
      event.preventDefault();
      cerrarConfirmacion();
    }
  });
  form.addEventListener('submit', event => {
    if (!backdrop.hidden) {event.preventDefault(); apply();}
  });
  recalc();
});
