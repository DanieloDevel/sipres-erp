document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector(".js-cotizador-catalogo-filtros");
    const inputs = document.querySelectorAll(".js-cotizador-catalogo-auto-submit");

    if (form && inputs.length) {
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
    }

    function sincronizarAlturaFilasCostos() {
        const filasCliente = document.querySelectorAll(".js-cotizador-cliente-row");

        filasCliente.forEach(function (filaCliente) {
            const detalleId = filaCliente.dataset.detalleId;

            if (!detalleId) {
                return;
            }

            const filaCosto = document.querySelector(
                '.js-cotizador-costo-row[data-detalle-id="' + detalleId + '"]'
            );

            if (!filaCosto) {
                return;
            }

            filaCosto.style.height = "auto";

            const alturaCliente = filaCliente.getBoundingClientRect().height;

            filaCosto.style.height = alturaCliente + "px";
        });
    }

    sincronizarAlturaFilasCostos();

    window.addEventListener("resize", function () {
        sincronizarAlturaFilasCostos();
    });

    const imagenes = document.querySelectorAll(".cotizador-partida-img, .ventas-product-thumb");

    imagenes.forEach(function (imagen) {
        if (imagen.complete) {
            sincronizarAlturaFilasCostos();
        } else {
            imagen.addEventListener("load", function () {
                sincronizarAlturaFilasCostos();
            });
        }
    });
});