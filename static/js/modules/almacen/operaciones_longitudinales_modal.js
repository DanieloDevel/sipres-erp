(() => {
    'use strict';
    if (!window.bootstrap?.Modal || !window.crypto?.randomUUID) return;

    const ajuste = document.getElementById('ajusteLongitudinalModal');
    const traslado = document.getElementById('trasladoLongitudinalModal');
    if (!ajuste || !traslado) return;

    const abrir = (modal, trigger, tipo) => {
        const form = modal.querySelector(`[data-long-form="${tipo}"]`);
        form.action = trigger.dataset.url;
        form.querySelector('[name="operacion-clave"]').value = crypto.randomUUID();
        form.querySelector('[name="operacion-version"]').value = trigger.dataset.version;
        modal.querySelector('[data-long-identificador]').textContent = trigger.dataset.identificador;
        if (tipo === 'ajuste') {
            form.querySelector('[name="operacion-metraje"]').value = trigger.dataset.metraje;
            form.querySelector('[name="operacion-motivo"]').value = '';
        } else {
            form.querySelector('[name="operacion-ubicacion"]').value = trigger.dataset.ubicacion;
            form.querySelector('[name="operacion-motivo"]').value = '';
        }
        bootstrap.Modal.getOrCreateInstance(modal, {focus: false}).show(trigger);
    };

    document.addEventListener('click', event => {
        const trigger = event.target.closest('[data-long-ajuste], [data-long-traslado]');
        if (!trigger || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        if (trigger.hasAttribute('data-long-ajuste')) abrir(ajuste, trigger, 'ajuste');
        else abrir(traslado, trigger, 'traslado');
    });
})();
