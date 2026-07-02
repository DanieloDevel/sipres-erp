document.addEventListener("DOMContentLoaded", function () {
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