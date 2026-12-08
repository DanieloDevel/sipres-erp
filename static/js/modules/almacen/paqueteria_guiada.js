(() => {
    'use strict';
    document.querySelectorAll('[data-paq-verificar]').forEach(form => {
        const filas = [...form.querySelectorAll('[data-paq-fila]')];
        const obs = form.querySelector('[data-paq-observaciones]');
        const refrescar = () => {
            let rechazo = false;
            filas.forEach(fila => {
                const r = fila.querySelector('[data-paq-recibida]');
                const d = fila.querySelector('[data-paq-rechazada]');
                const a = fila.querySelector('[data-paq-aceptada]');
                d.max = r.value || '0';
                const valido = r.value !== '' && d.value !== '' && r.checkValidity() && d.checkValidity();
                a.textContent = valido ? (Math.round(Number(r.value)*100) - Math.round(Number(d.value)*100))/100 : '—';
                rechazo ||= Number(d.value) > 0;
            });
            obs.required = rechazo;
        };
        form.addEventListener('input', refrescar);
        form.querySelector('[data-paq-todo]').addEventListener('click', () => {
            filas.forEach(fila => {
                fila.querySelector('[data-paq-recibida]').value = fila.dataset.pendiente;
                fila.querySelector('[data-paq-rechazada]').value = '0';
            });
            refrescar();
        });
        refrescar();
    });
})();
