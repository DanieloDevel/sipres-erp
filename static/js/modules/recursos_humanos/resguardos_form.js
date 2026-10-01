document.addEventListener("DOMContentLoaded", function () {
    const fotos = Array.from(document.querySelectorAll("[data-foto-resguardo]"));
    const agregar = document.getElementById("agregarFotoResguardo");
    fotos.forEach((foto, i) => { foto.hidden = i > 0 && !foto.dataset.contenido; });
    if (agregar) {
        const actualizar = () => { agregar.hidden = !fotos.some(foto => foto.hidden); };
        agregar.addEventListener("click", () => {
            const siguiente = fotos.find(foto => foto.hidden);
            if (siguiente) siguiente.hidden = false;
            actualizar();
        });
        actualizar();
    }
    const cameraButtons = document.querySelectorAll("[data-camera-target]");

    cameraButtons.forEach(function (button) {
        button.addEventListener("click", function () {
            const inputId = button.dataset.cameraTarget;
            const input = document.getElementById(inputId);

            if (input) {
                input.click();
            }
        });
    });
});
