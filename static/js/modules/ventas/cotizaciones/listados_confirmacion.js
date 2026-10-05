document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form[data-sipres-confirm='true']").forEach(function (formulario) {
        formulario.addEventListener("submit", function (event) {
            if (formulario.dataset.sipresConfirmado === "true") return;

            event.preventDefault();
            window.SiPREsModal.confirmar({
                titulo: formulario.dataset.confirmTitle || "Confirmar acción",
                mensaje: formulario.dataset.confirmMessage || "¿Deseas continuar?",
                variante: "warning",
                textoConfirmar: "Confirmar",
                onConfirmar: function () {
                    formulario.dataset.sipresConfirmado = "true";
                    formulario.requestSubmit(event.submitter || undefined);
                },
            });
        });
    });
});
