/* SiPREs: encabezados flotantes de Partidas y Costos internos.
 * Las tablas usan .table-responsive para scroll horizontal; position:sticky
 * sobre th no se fija al scroll vertical exterior en ese diseño. Por eso
 * se replica SOLAMENTE el texto visible en una capa sin interacción.
 * Se respetan las anchuras y el desplazamiento horizontal de cada tabla.
 */
(function () {
    "use strict";

    function iniciar() {
        const tablas = [
            document.querySelector(".cotizador-cliente .cotizador-tabla-cliente"),
            document.querySelector(".cotizador-costos .cotizador-tabla-costos"),
        ].filter(Boolean);
        if (!tablas.length) return;

        const cabeceraPrincipal = document.querySelector(".cotizacion-sticky-header");
        const capas = tablas.map(function (tabla) {
            const contenedor = tabla.closest(".table-responsive");
            const cabecera = tabla.querySelector("thead");
            if (!contenedor || !cabecera) return null;

            const capa = document.createElement("div");
            capa.className = "cotizador-encabezado-flotante";
            capa.setAttribute("aria-hidden", "true");
            capa.hidden = true;
            document.body.appendChild(capa);

            const columnas = Array.from(cabecera.querySelectorAll("th"));
            const copias = columnas.map(function (th) {
                const copia = document.createElement("div");
                copia.className = "cotizador-encabezado-columna";
                copia.textContent = th.textContent.trim().replace(/\s+/g, " ");
                capa.appendChild(copia);
                return copia;
            });
            return { tabla, contenedor, cabecera, capa, columnas, copias };
        }).filter(Boolean);

        if (!capas.length) return;
        let solicitado = false;

        function actualizar() {
            solicitado = false;
            const limiteSuperior = cabeceraPrincipal ?
                Math.max(0, Math.min(innerHeight, cabeceraPrincipal.getBoundingClientRect().bottom)) : 0;

            capas.forEach(function (grupo) {
                const rContenedor = grupo.contenedor.getBoundingClientRect();
                const rCabecera = grupo.cabecera.getBoundingClientRect();
                const alto = rCabecera.height;
                const izquierda = Math.max(0, rContenedor.left);
                const derecha = Math.min(innerWidth, rContenedor.right);
                const visible = derecha > izquierda && alto > 0 &&
                    limiteSuperior < innerHeight - alto &&
                    rCabecera.bottom <= limiteSuperior &&
                    rContenedor.bottom > limiteSuperior + alto &&
                    rContenedor.top <= limiteSuperior;

                grupo.capa.hidden = !visible;
                if (!visible) return;

                const { style } = grupo.capa;
                style.left = izquierda + "px";
                style.top = limiteSuperior + "px";
                style.width = (derecha - izquierda) + "px";
                style.height = alto + "px";

                grupo.columnas.forEach(function (th, indice) {
                    const rCelda = th.getBoundingClientRect();
                    const columna = grupo.copias[indice];
                    columna.style.left = (rCelda.left - izquierda) + "px";
                    columna.style.width = rCelda.width + "px";
                    columna.style.height = alto + "px";
                });
            });
        }

        function programar() {
            if (!solicitado) {
                solicitado = true;
                requestAnimationFrame(actualizar);
            }
        }

        // Captura también los scrolls de paneles/iframes embebidos.
        document.addEventListener("scroll", programar, true);
        window.addEventListener("scroll", programar, { passive: true });
        window.addEventListener("resize", programar, { passive: true });
        window.addEventListener("orientationchange", programar);
        if ("ResizeObserver" in window) {
            const observador = new ResizeObserver(programar);
            capas.forEach(function (grupo) {
                observador.observe(grupo.tabla);
                observador.observe(grupo.contenedor);
            });
            if (cabeceraPrincipal) observador.observe(cabeceraPrincipal);
        }
        programar();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", iniciar);
    } else {
        iniciar();
    }
})();
