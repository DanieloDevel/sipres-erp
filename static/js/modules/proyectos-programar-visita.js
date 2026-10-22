document.addEventListener("DOMContentLoaded", function () {
    const pagina = document.querySelector(".programar-visita-page");
    const csrf = document.querySelector("input[name='csrfmiddlewaretoken']")?.value;

    function textoRestante(fechaIso) {
        if (!fechaIso) return "";
        const segundos = Math.max(0, Math.floor((new Date(fechaIso).getTime() - Date.now()) / 1000));
        const horas = Math.floor(segundos / 3600);
        const minutos = Math.floor((segundos % 3600) / 60);
        return `Este aviso desaparecerá en ${horas} h ${minutos} min`;
    }

    function pintarDisponibilidad(id, estado) {
        document.querySelectorAll(`.js-trabajador-card[data-trabajador-id='${id}']`).forEach(function (card) {
            const input = card.querySelector("input[type='checkbox']");
            const badge = card.querySelector(".js-disponibilidad-badge");
            const contexto = card.querySelector(".js-disponibilidad-contexto");
            if (input) input.disabled = Boolean(estado.bloquea);
            if (badge) {
                badge.textContent = estado.etiqueta;
                badge.classList.remove("sipres-badge--success", "sipres-badge--warning", "sipres-badge--danger");
                badge.classList.add(estado.bloquea ? "sipres-badge--danger" : (estado.estado === "JORNADA_PROLONGADA" ? "sipres-badge--warning" : "sipres-badge--success"));
                badge.dataset.avisoHasta = estado.aviso_hasta || "";
            }
            if (contexto) {
                contexto.textContent = [estado.servicio, textoRestante(estado.aviso_hasta)].filter(Boolean).join(" · ");
            }
        });
    }

    async function actualizarDisponibilidad() {
        if (!pagina?.dataset.disponibilidadUrl || !csrf) return;
        try {
            const respuesta = await fetch(pagina.dataset.disponibilidadUrl, {
                method: "POST",
                headers: {"X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest"},
                credentials: "same-origin",
            });
            if (!respuesta.ok) return;
            const datos = await respuesta.json();
            Object.entries(datos.trabajadores || {}).forEach(([id, estado]) => pintarDisponibilidad(id, estado));
        } catch (_) {
            // La validación backend continúa siendo la autoridad si la consulta falla.
        }
    }

    document.querySelectorAll(".visita-technician-check").forEach(function (input) {
        input.addEventListener("change", function () {
            if (input.checked) {
                document.querySelectorAll(`.visita-technician-check[value='${input.value}']`).forEach(function (otro) {
                    if (otro !== input) otro.checked = false;
                });
            }
            actualizarContadorParticipantes();
        });
    });

    function actualizarContadorParticipantes() {
        const contador = document.querySelector(".js-participantes-count");
        if (!contador) return;
        contador.textContent = document.querySelectorAll(
            ".js-participante-adicional:checked"
        ).length.toString();
    }

    actualizarContadorParticipantes();

    actualizarDisponibilidad();
    window.setInterval(function () {
        document.querySelectorAll(".js-disponibilidad-badge[data-aviso-hasta]").forEach(function (badge) {
            if (!badge.dataset.avisoHasta) return;
            const contexto = badge.closest(".js-trabajador-card")?.querySelector(".js-disponibilidad-contexto");
            if (contexto) {
                const servicio = contexto.textContent.split(" · Este aviso")[0];
                contexto.textContent = [servicio, textoRestante(badge.dataset.avisoHasta)].filter(Boolean).join(" · ");
            }
        });
    }, 60000);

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
                textoConfirmar: "Enviar a Almacén",
                onConfirmar: function () {
                    formulario.dataset.sipresConfirmado = "true";
                    formulario.requestSubmit(botonEnvio || undefined);
                },
            });
        });
    });
});
