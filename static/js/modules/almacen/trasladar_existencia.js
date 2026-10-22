document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector("[data-traslado-form]");
    if (!form) return;
    const cantidad = form.querySelector("[name='cantidad']");
    const decision = form.querySelector("[data-decision-origen]");
    const conservar = form.querySelector("[name='gestion_posicion_origen'][value='CONSERVAR']");
    const total = Number(form.dataset.saldoTotal || 0);
    const reservado = Number(form.dataset.saldoReservado || 0);
    const actualizar = function () {
        const valor = Number(cantidad?.value || 0);
        const esTotal = reservado === 0 && valor > 0 && Math.abs(valor - total) < 0.001;
        decision.hidden = !esTotal;
        if (!esTotal && conservar) conservar.checked = true;
    };
    cantidad?.addEventListener("input", actualizar);
    actualizar();
});
