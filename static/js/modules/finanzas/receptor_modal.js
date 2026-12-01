(() => {
    "use strict";
    const dialog = document.querySelector('[data-receptor-dialog]');
    const open = document.querySelector('[data-receptor-open]');
    if (!dialog || !open) return;
    const form = dialog.querySelector('form');
    const select = document.querySelector('[data-prefactura-form] [name="cliente"]');
    const msg = dialog.querySelector('[data-receptor-modal-message]');
    const save = dialog.querySelector('[data-receptor-save]');
    const label = open.querySelector('[data-receptor-button-label]');
    const status = document.querySelector('[data-receptor-status]');
    let busy = false;
    const currentId = () => open.dataset.cliente || (select && select.value) || '';
    const sync = () => {
        open.disabled = !currentId();
        if (select) label.textContent = status && status.textContent.includes('vigente;') ? 'Actualizar datos fiscales' : 'Registrar datos fiscales';
    };
    if (select) select.addEventListener('change', sync);
    sync();
    function lock(value) {
        busy = value; save.disabled = value;
        dialog.querySelectorAll('[data-receptor-close]').forEach(b => b.disabled = value);
    }
    async function json(response) {
        if (response.redirected) throw Error('La sesión expiró. Inicia sesión nuevamente.');
        let data;
        try { data = await response.json(); } catch (_) { throw Error('No fue posible consultar o guardar los datos fiscales.'); }
        if (!response.ok) throw Error(data.errors ? Object.entries(data.errors).map(([key, values]) => `${key === '__all__' ? 'Datos fiscales' : key}: ${values.join(' ')}`).join('\n') : (data.error || 'No fue posible completar la operación.'));
        return data;
    }
    open.addEventListener('click', async () => {
        if (busy || !currentId()) return;
        form.reset(); msg.textContent = ''; form.elements.cliente.value = currentId();
        dialog.querySelector('[data-receptor-modal-name]').textContent = select ? select.selectedOptions[0].textContent : document.querySelector('.finanzas-mesa__receptor .finanzas-mesa__readonly strong').textContent;
        dialog.showModal(); lock(true); msg.textContent = 'Consultando datos fiscales…';
        try {
            const url = new URL(form.action, location.href); url.searchParams.set('cliente', currentId());
            const data = await json(await fetch(url, {credentials:'same-origin', headers:{Accept:'application/json'}}));
            Object.entries(data.datos).forEach(([key, value]) => { if (form.elements.namedItem(key)) form.elements.namedItem(key).value = value || ''; });
            dialog.querySelector('[data-receptor-modal-name]').textContent = data.nombre;
            msg.textContent = ''; lock(false);
        } catch (error) { lock(false); save.disabled = true; msg.textContent = error.message; }
    });
    dialog.querySelectorAll('[data-receptor-close]').forEach(b => b.addEventListener('click', () => { if (!busy) dialog.close(); }));
    dialog.addEventListener('cancel', e => { if (busy) e.preventDefault(); });
    form.addEventListener('submit', async e => {
        e.preventDefault(); if (busy || save.disabled) return;
        if (form.elements.cliente.value !== currentId()) { msg.textContent = 'El cliente cambió. Cierra el modal y vuelve a abrirlo.'; return; }
        lock(true); msg.textContent = '';
        try {
            const data = await json(await fetch(form.action, {method:'POST', body:new FormData(form), credentials:'same-origin', headers:{Accept:'application/json'}}));
            document.dispatchEvent(new CustomEvent('finanzas:receptor-guardado', {detail:data}));
            Object.entries(data).forEach(([key,value]) => { const field = document.querySelector(`[data-receptor-field="${key}"]`); if (field) field.textContent = value || '—'; });
            if (status) { status.textContent = `Versión fiscal v${data.version} registrada; revisar antes de completar.`; status.classList.remove('finanzas-mesa__status-pending','is-warning'); status.classList.add('finanzas-mesa__status-ok'); }
            label.textContent = 'Actualizar datos fiscales'; lock(false); dialog.close();
        } catch(error) { lock(false); msg.textContent = error.message; }
    });
})();
