document.addEventListener('DOMContentLoaded', () => {
  const root = document.querySelector('[data-postop-list]');
  if (!root) return;
  const rows = [...root.querySelectorAll('[data-postop-row]')];
  const search = root.querySelector('[data-postop-search]');
  const status = root.querySelector('[data-postop-status]');
  const count = root.querySelector('[data-postop-count]');
  const empty = root.querySelector('[data-postop-empty]');
  const serverEmpty = root.querySelector('[data-server-empty]');
  const normalize = (value) => String(value || '').normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('es-MX').trim();
  const apply = () => {
    const terms = normalize(search?.value).split(/\s+/).filter(Boolean);
    let visible = 0;
    rows.forEach((row) => {
      const text = normalize(row.dataset.search);
      const matches = terms.every((term) => text.includes(term))
        && (!status?.value || row.dataset.status === status.value);
      row.hidden = !matches;
      if (matches) visible += 1;
    });
    if (count) count.textContent = `${visible} ${visible === 1 ? 'visible' : 'visibles'}`;
    if (empty) empty.hidden = rows.length === 0 || visible > 0;
    if (serverEmpty) serverEmpty.hidden = rows.length > 0;
  };
  search?.addEventListener('input', apply);
  status?.addEventListener('change', apply);
  root.querySelector('[data-postop-clear]')?.addEventListener('click', () => {
    if (status) status.value = '';
    apply();
  });
  apply();
});
