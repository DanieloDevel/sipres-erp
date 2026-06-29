document.addEventListener("DOMContentLoaded", function () {
    configurarFiltrosEstadosAsistencia();
});


function configurarFiltrosEstadosAsistencia() {
    const btnNomina = document.getElementById("btnEstadosNomina");
    const btnTodos = document.getElementById("btnEstadosTodos");
    const btnLimpiar = document.getElementById("btnEstadosLimpiar");
    const checks = document.querySelectorAll(".asistencia-estado-check");

    if (btnNomina) {
        btnNomina.addEventListener("click", function () {
            checks.forEach(function (check) {
                check.checked = check.dataset.nomina === "true";
            });
        });
    }

    if (btnTodos) {
        btnTodos.addEventListener("click", function () {
            checks.forEach(function (check) {
                check.checked = true;
            });
        });
    }

    if (btnLimpiar) {
        btnLimpiar.addEventListener("click", function () {
            checks.forEach(function (check) {
                check.checked = false;
            });
        });
    }
}