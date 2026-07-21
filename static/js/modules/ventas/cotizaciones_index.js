document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector(".js-ventas-cotizaciones-filtros");
    const inputs = document.querySelectorAll(".js-ventas-cotizaciones-auto-submit");

    if (!form || !inputs.length) {
        return;
    }

    let timer = null;

    inputs.forEach(function (input) {
        input.addEventListener("input", function () {
            clearTimeout(timer);

            timer = setTimeout(function () {
                form.submit();
            }, 450);
        });

        input.addEventListener("change", function () {
            form.submit();
        });
    });
});