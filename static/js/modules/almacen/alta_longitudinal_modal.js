(() => {
    const root = document.getElementById('altaLongitudinalModal');
    if (!root || !window.bootstrap?.Modal) return;
    const map = document.getElementById('mapaRackModal');
    const dialog = bootstrap.Modal.getOrCreateInstance(root, {focus: false});
    let opener = null;
    document.querySelectorAll('[data-alta-longitudinal]').forEach(link => {
        link.addEventListener('click', event => {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault(); opener = link; dialog.show(link);
        });
    });
    // El mapa es hijo del modal Bootstrap, así el foco no escapa al fondo.
    // Escape cierra primero el mapa, nunca ambos diálogos a la vez.
    root.addEventListener('keydown', event => {
        if (event.key === 'Escape' && map?.classList.contains('is-open')) {
            event.preventDefault(); event.stopImmediatePropagation();
            map.querySelector('.js-cerrar-mapa-rack')?.click();
        }
    }, true);
    root.addEventListener('hide.bs.modal', event => {
        if (map?.classList.contains('is-open')) event.preventDefault();
    });
    root.addEventListener('shown.bs.modal', () => root.querySelector('[name="operacion-estado"]')?.focus());
    root.addEventListener('hidden.bs.modal', () => { opener?.focus(); });
    if (root.dataset.reabrir === '1') dialog.show();
})();
