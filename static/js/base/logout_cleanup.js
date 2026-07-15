document.addEventListener("DOMContentLoaded", function () {
    const logoutForms = document.querySelectorAll(".js-sipres-logout-form");

    if (!logoutForms.length) {
        return;
    }

    function limpiarPestanasWorkspace() {
        const clavesAEliminar = [];

        for (let i = 0; i < localStorage.length; i++) {
            const clave = localStorage.key(i);

            if (!clave) {
                continue;
            }

            const claveNormalizada = clave.toLowerCase();

            const pareceWorkspace =
                claveNormalizada.includes("workspace") ||
                claveNormalizada.includes("tab") ||
                claveNormalizada.includes("tabs") ||
                claveNormalizada.includes("pestana") ||
                claveNormalizada.includes("pestaña");

            const pareceSipres =
                claveNormalizada.includes("sipres") ||
                claveNormalizada.includes("workspace");

            if (pareceWorkspace && pareceSipres) {
                clavesAEliminar.push(clave);
            }
        }

        clavesAEliminar.forEach(function (clave) {
            localStorage.removeItem(clave);
        });

        sessionStorage.clear();
    }

    logoutForms.forEach(function (form) {
        form.addEventListener("submit", function () {
            limpiarPestanasWorkspace();
        });
    });
});