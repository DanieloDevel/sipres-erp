(function () {
    "use strict";

    function iniciarAltaContextual() {
        const selector = document.getElementById("id_crear_producto");
        const contenedor = document.getElementById("altaContextualProductoNuevo");
        const campos = document.getElementById("altaContextualProductoNuevoCampos");
        if (!selector || !contenedor || !campos) {
            return;
        }

        const sincronizar = function () {
            const crearProducto = selector.checked;
            campos.disabled = !crearProducto;
            if (crearProducto) {
                contenedor.open = true;
            }
        };

        selector.addEventListener("change", sincronizar);
        sincronizar();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", iniciarAltaContextual);
    } else {
        iniciarAltaContextual();
    }
}());
