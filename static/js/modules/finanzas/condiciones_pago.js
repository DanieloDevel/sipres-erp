(() => {
    "use strict";
    const panel = document.querySelector('[data-condiciones-pago]');
    if (!panel) return;
    const metodo = panel.querySelector('[name="metodo_pago"]');
    const forma = panel.querySelector('[name="forma_pago"]');
    const uso = panel.querySelector('[name="uso_cfdi"]');
    const aviso = panel.querySelector('[data-condiciones-aviso]');
    const cliente = document.querySelector('[data-prefactura-form] [name="cliente"]');
    let receptor = {regimen_fiscal: panel.dataset.regimen, rfc: panel.dataset.rfc};
    let receivers = {};
    try { receivers = JSON.parse(document.getElementById('prefactura-receptores-fiscales')?.textContent || '{}'); } catch (_) {}
    function syncPago() {
        if (metodo.value === 'PPD') forma.value = '99';
        else if (metodo.value === 'PUE' && forma.value === '99') forma.value = '';
        Array.from(forma.options).forEach(o => {
            const bloquear = metodo.value === 'PPD' ? o.value !== '99' : metodo.value === 'PUE' && o.value === '99';
            o.disabled = bloquear; o.hidden = bloquear;
        });
        // No deshabilitar el select entero: su valor debe enviarse en el POST.
        aviso.textContent = metodo.value === 'PPD' ? 'PPD utiliza forma 99. Los cobros se documentarán posteriormente cuando corresponda.' : 'Confirma el medio de pago y uso CFDI con el receptor. No se timbra este documento.';
    }
    function syncUso() {
        const regimen = String(receptor?.regimen_fiscal || '').slice(0,3);
        const rfc = String(receptor?.rfc || '').toUpperCase();
        const generico = ['XAXX010101000','XEXX010101000'].includes(rfc);
        Array.from(uso.options).forEach(o => {
            if (!o.value) return;
            const valido = !!regimen && o.dataset.regimenes.split(' ').includes(regimen) && (!generico || o.value === 'S01') && (o.dataset.fisica !== '1' || rfc.length === 13);
            if (!valido && o.selected) uso.value = '';
            o.disabled = !valido; o.hidden = !valido;
        });
    }
    if (cliente) {
        const cargar = () => { receptor = receivers[String(cliente.value)] || {}; syncUso(); };
        cliente.addEventListener('change', cargar); cargar();
    }
    document.addEventListener('finanzas:receptor-guardado', e => {
        receptor = e.detail || {}; if (cliente) receivers[String(cliente.value)] = receptor; syncUso();
    });
    metodo.addEventListener('change', syncPago);
    syncPago(); syncUso();
})();
