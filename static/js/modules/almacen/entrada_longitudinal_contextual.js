(() => {
  const init = () => {
    const form = document.getElementById('entradaLongitudinalContextual');
    if (!form) return;
    const rows = document.getElementById('filasPresentaciones');
    const count = document.getElementById('id_presentaciones-TOTAL_FORMS');
    const add = document.getElementById('agregarPresentacion');
    function update() {
      let units = 0, mm = 0;
      for (const row of rows.querySelectorAll('[data-fila-presentacion]')) {
        const deleted = row.querySelector('[name$="-DELETE"]').checked;
        for (const input of row.querySelectorAll('select,input:not([name$="-DELETE"])')) {
          input.disabled = deleted;
        }
        row.classList.toggle('opacity-50', deleted);
        if (deleted) continue;
        const n = Number(row.querySelector('[name$="-cantidad"]').value);
        const m = Number(row.querySelector('[name$="-metraje"]').value);
        if (Number.isInteger(n) && n > 0 && n <= 100 && Number.isFinite(m) && m > 0) {
          units += n; mm += Math.round(m * 1000) * n;
        }
      }
      document.getElementById('totalPresentaciones').textContent = String(units);
      document.getElementById('totalMetros').textContent = (mm / 1000).toLocaleString('es-MX', {minimumFractionDigits:3,maximumFractionDigits:3}) + ' m';
      add.disabled = Number(count.value) >= 100;
    }
    add.addEventListener('click', () => {
      const i = Number(count.value);
      if (i >= 100) return;
      rows.insertAdjacentHTML('beforeend', document.getElementById('plantillaPresentacion').innerHTML.replaceAll('__prefix__', String(i)));
      count.value = String(i + 1);
      update();
    });
    form.addEventListener('input', update);
    form.addEventListener('change', update);
    update();
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
