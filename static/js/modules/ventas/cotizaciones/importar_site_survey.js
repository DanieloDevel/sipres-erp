(function () {
    "use strict";

    function formatBytes(bytes) {
        if (bytes < 1024) return bytes + " B";
        if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
        return (bytes / (1024 * 1024)).toFixed(1) + " MB";
    }

    function initialize(form) {
        const input = form.querySelector(".js-site-survey-file");
        const summary = form.querySelector(".js-site-survey-file-summary");
        const name = form.querySelector(".js-site-survey-file-name");
        const size = form.querySelector(".js-site-survey-file-size");
        const message = form.querySelector(".js-site-survey-import-message");
        const submit = form.querySelector(".js-site-survey-import-submit");
        const icon = form.querySelector(".js-site-survey-import-icon");
        const text = form.querySelector(".js-site-survey-import-text");
        const expediente = form.querySelector(".js-site-survey-expediente");
        const confirmar = form.querySelector(".js-site-survey-confirmar");
        const confirmacionWrap = form.querySelector(".js-site-survey-confirmacion-wrap");
        const expedienteSummary = form.querySelector(".js-site-survey-expediente-summary");
        const maxBytes = Number(form.dataset.maxBytes || 0);

        function showMessage(content, kind) {
            message.className = "alert mt-3 mb-0 js-site-survey-import-message alert-" + kind;
            message.textContent = content;
        }

        function clearMessage() {
            message.className = "alert d-none mt-3 mb-0 js-site-survey-import-message";
            message.textContent = "";
        }

        function validateFile() {
            clearMessage();
            const file = input.files && input.files[0];
            if (!file) {
                summary.classList.add("d-none");
                return "Selecciona un archivo JSON.";
            }
            name.textContent = file.name;
            size.textContent = formatBytes(file.size);
            summary.classList.remove("d-none");
            if (!file.name.toLowerCase().endsWith(".json")) {
                return "El archivo debe tener extensión .json.";
            }
            if (file.size === 0) return "El archivo está vacío.";
            if (maxBytes && file.size > maxBytes) {
                return "El archivo excede el límite de " + formatBytes(maxBytes) + ".";
            }
            return "";
        }

        input.addEventListener("change", function () {
            const error = validateFile();
            if (error) showMessage(error, "danger");
        });

        function updateExpedienteSelection() {
            if (!expediente || !confirmar || !confirmacionWrap || !expedienteSummary) return;
            const selected = expediente.options[expediente.selectedIndex];
            if (!expediente.value) {
                confirmar.checked = false;
                confirmacionWrap.classList.add("d-none");
                expedienteSummary.classList.add("d-none");
                expedienteSummary.textContent = "";
                return;
            }
            expedienteSummary.textContent = selected ? selected.textContent.trim() : "";
            expedienteSummary.classList.remove("d-none");
            confirmacionWrap.classList.remove("d-none");
        }

        if (expediente) {
            expediente.addEventListener("change", updateExpedienteSelection);
            updateExpedienteSelection();
        }

        form.addEventListener("submit", async function (event) {
            event.preventDefault();
            const error = validateFile();
            if (error) {
                showMessage(error, "danger");
                input.focus();
                return;
            }
            if (expediente && expediente.value && (!confirmar || !confirmar.checked)) {
                showMessage(
                    "Confirma que el Site Survey corresponde al expediente seleccionado.",
                    "danger"
                );
                if (confirmar) confirmar.focus();
                return;
            }
            const formData = new FormData(form);
            submit.disabled = true;
            input.disabled = true;
            icon.className = "spinner-border spinner-border-sm js-site-survey-import-icon";
            text.textContent = "Procesando";
            try {
                const response = await fetch(form.action, {
                    method: "POST",
                    body: formData,
                    credentials: "same-origin",
                    headers: {"X-Requested-With": "XMLHttpRequest"}
                });
                let data;
                try {
                    data = await response.json();
                } catch (_error) {
                    data = {message: "El servidor devolvió una respuesta inesperada."};
                }
                if (!response.ok || !data.ok) {
                    const details = data.errors
                        ? Object.values(data.errors).flat().join(" ")
                        : "";
                    throw new Error([data.message, details].filter(Boolean).join(" "));
                }
                showMessage(data.message, "success");
                window.location.assign(data.redirect_url);
            } catch (requestError) {
                showMessage(requestError.message || "No fue posible importar el archivo.", "danger");
                submit.disabled = false;
                input.disabled = false;
                icon.className = "bi bi-upload js-site-survey-import-icon";
                text.textContent = "Validar e importar";
            }
        });
    }

    document.addEventListener("DOMContentLoaded", function () {
        document.querySelectorAll(".js-site-survey-import-form").forEach(initialize);
    });
}());
