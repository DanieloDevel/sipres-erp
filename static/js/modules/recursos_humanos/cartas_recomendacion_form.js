document.addEventListener("DOMContentLoaded", function () {
    const tipoPersona = document.querySelector("[data-carta-tipo-persona]");
    const trabajador = document.querySelector("[data-carta-trabajador]");
    const personaRecomendada = document.querySelector("[data-carta-persona-recomendada]");

    const trabajadorBox = document.getElementById("cartaTrabajadorBox");
    const personaExternaBox = document.getElementById("cartaPersonaExternaBox");

    if (!tipoPersona || !trabajadorBox || !personaExternaBox) {
        return;
    }

    function actualizarCampos() {
        const valor = tipoPersona.value;

        if (valor === "TRABAJADOR") {
            trabajadorBox.style.display = "";
            personaExternaBox.style.display = "none";

            if (personaRecomendada) {
                personaRecomendada.value = "";
            }
        } else {
            trabajadorBox.style.display = "none";
            personaExternaBox.style.display = "";

            if (trabajador) {
                trabajador.value = "";
            }
        }
    }

    tipoPersona.addEventListener("change", actualizarCampos);

    actualizarCampos();
});