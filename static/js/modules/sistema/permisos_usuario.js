document.addEventListener("DOMContentLoaded", function () {
    const permisosExtra = document.querySelectorAll(".permiso-extra");

    permisosExtra.forEach(function (checkbox) {
        checkbox.addEventListener("change", function () {
            if (!checkbox.checked) {
                return;
            }

            const verName = checkbox.dataset.verName;
            const verCheckbox = document.querySelector(`input[name="${verName}"]`);

            if (verCheckbox && !verCheckbox.disabled) {
                verCheckbox.checked = true;
            }
        });
    });
});