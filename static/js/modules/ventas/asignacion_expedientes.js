document.addEventListener('DOMContentLoaded', () => {
  const panel = document.getElementById('drawerReasignacion');
  if (!panel) return;
  const form = panel.querySelector('.js-form-reasignar-expediente');
  const responsable = panel.querySelector('#nuevoCotizador');
  document.querySelectorAll('.js-reasignar-expediente').forEach((button) => {
    button.addEventListener('click', () => {
      // URLs se insertan desde Django en botones para evitar construcción manual.
      form.action = button.dataset.url;
      panel.querySelector('.js-reasignar-folio').textContent = button.dataset.folio || '';
      panel.querySelector('.js-reasignar-cliente').textContent = button.dataset.cliente || '';
      responsable.value = button.dataset.responsableId || '';
      panel.querySelector('#notaAsignacion').value = '';
    });
  });
});
