document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form[data-sipres-confirm='true']").forEach(function (formulario) {
        formulario.addEventListener("submit", function (evento) {
            if (formulario.dataset.sipresConfirmado === "true") {
                return;
            }

            evento.preventDefault();
            const botonEnvio = evento.submitter;

            window.SiPREsModal.confirmar({
                titulo: formulario.dataset.confirmTitle || "Confirmar acción",
                mensaje: formulario.dataset.confirmMessage || "¿Deseas continuar?",
                variante: "warning",
                textoConfirmar: "Confirmar",
                onConfirmar: function () {
                    formulario.dataset.sipresConfirmado = "true";
                    formulario.requestSubmit(botonEnvio || undefined);
                },
            });
        });
    });

    document.querySelectorAll(".evidencia-file-input").forEach(function (input) {
        const salida = document.querySelector(`[data-file-name-for="${input.id}"]`);
        input.addEventListener("change", function () {
            if (salida) {
                salida.textContent = input.files?.[0]?.name || "Sin archivo seleccionado";
            }
        });
    });
});
