(() => {
    "use strict";
    // Floatformat:3u supplies unlocalized decimals; use integer millimetres.
    const mm = value => Math.round(Number(value) * 1000);
    const metros = value => (value / 1000).toFixed(3) + " m";
    document.querySelectorAll('.prep-unidades-form[data-pendiente]').forEach(form => {
        const boxes = Array.from(form.querySelectorAll('input[name="unidad_id"]'));
        const pendiente = mm(form.dataset.pendiente);
        const button = form.querySelector('button[type="submit"]');
        const refresh = () => {
            const selected = boxes.filter(box => box.checked);
            const total = selected.reduce((sum, box) => sum + mm(box.dataset.metraje), 0);
            form.querySelector('[data-respaldo-count]').textContent = String(selected.length);
            form.querySelector('[data-respaldo-total]').textContent = metros(total);
            form.querySelector('[data-respaldo-extra]').textContent = metros(Math.max(0, total - pendiente));
            button.disabled = selected.length === 0;
        };
        boxes.forEach(box => box.addEventListener('change', refresh));
        refresh();
    });
})();
