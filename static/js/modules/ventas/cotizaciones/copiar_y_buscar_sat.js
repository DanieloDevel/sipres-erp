/*
 * SiPREs - UX para copiar títulos/descripciones y buscar clave SAT en Google.
 * No llama al backend ni modifica datos: solo interacción del navegador.
 */
(function () {
    "use strict";

    function normalizar(texto, limite) {
        return String(texto || "").replace(/\s+/g, " ").trim().slice(0, limite);
    }

    function valorActual(elemento) {
        if (!elemento) return "";
        const texto = "value" in elemento ? elemento.value : elemento.textContent;
        return String(texto || "").trim();
    }

    // Respaldo para navegadores que abren SiPREs mediante HTTP por IP.
    function copiarCompatibilidad(texto) {
        const activo = document.activeElement;
        const temporal = document.createElement("textarea");
        temporal.value = texto;
        temporal.setAttribute("readonly", "");
        temporal.setAttribute("aria-hidden", "true");
        temporal.style.position = "fixed";
        temporal.style.left = "-9999px";
        temporal.style.top = "0";
        document.body.appendChild(temporal);
        temporal.focus();
        temporal.select();
        let copiado = false;
        try {
            copiado = document.execCommand("copy");
        } catch (_error) {
            copiado = false;
        } finally {
            temporal.remove();
            if (activo && typeof activo.focus === "function") {
                activo.focus({ preventScroll: true });
            }
        }
        return copiado;
    }

    async function copiarTexto(texto) {
        if (navigator.clipboard && window.isSecureContext) {
            try {
                await navigator.clipboard.writeText(texto);
                return true;
            } catch (_error) {
                // Algunos navegadores bloquean la API: intentar método alternativo.
            }
        }
        return copiarCompatibilidad(texto);
    }

    function insertarBotonCopiar(elemento, etiqueta) {
        if (!elemento || elemento.dataset.sipresBotonCopiar === "1") return;
        elemento.dataset.sipresBotonCopiar = "1";

        const boton = document.createElement("button");
        boton.type = "button";
        boton.className = "btn btn-sm btn-outline-secondary ms-1 my-1 js-copiar-campo-partida";
        boton.title = etiqueta;
        boton.setAttribute("aria-label", etiqueta);
        boton.innerHTML = '<i class="bi bi-copy" aria-hidden="true"></i> ' + etiqueta;
        elemento.insertAdjacentElement("afterend", boton);

        boton.addEventListener("click", async function () {
            const texto = valorActual(elemento);
            if (!texto) {
                boton.textContent = "Campo vacío";
                window.setTimeout(function () {
                    boton.innerHTML = '<i class="bi bi-copy" aria-hidden="true"></i> ' + etiqueta;
                }, 1600);
                return;
            }
            const copiado = await copiarTexto(texto);
            if (copiado) {
                boton.innerHTML = '<i class="bi bi-check2" aria-hidden="true"></i> Copiado';
                window.setTimeout(function () {
                    boton.innerHTML = '<i class="bi bi-copy" aria-hidden="true"></i> ' + etiqueta;
                }, 1600);
            } else {
                // Último recurso, si el navegador restringe el portapapeles.
                window.prompt("El navegador impidió copiar automáticamente. Copia este texto:", texto);
            }
        });
    }

    function instalarBotonesDePartidas() {
        document.querySelectorAll("tr.js-cotizador-cliente-row").forEach(function (fila) {
            const celda = fila.querySelector(".cotizador-desc-cell");
            if (!celda) return;

            const titulo = celda.querySelector('input[name="nombre_concepto"]') ||
                celda.querySelector("strong");
            const descripcion = celda.querySelector('textarea[name="descripcion"]') ||
                celda.querySelector(".text-muted.small");

            insertarBotonCopiar(titulo, "");
            insertarBotonCopiar(descripcion, "");
        });
    }

    function instalarBusquedaGoogle() {
        const modal = document.getElementById("modalClaveSAT");
        if (!modal || modal.querySelector(".js-google-clave-sat")) return;

        const grupoBusqueda = modal.querySelector(".cotizador-sat-search-box .input-group");
        if (!grupoBusqueda) return;

        let botonOrigen = null;
        modal.addEventListener("show.bs.modal", function (evento) {
            botonOrigen = evento.relatedTarget || null;
        });

        const contenedor = document.createElement("div");
        contenedor.className = "d-flex flex-column align-items-end gap-1 mt-2";

        const enlace = document.createElement("a");
        enlace.className = "btn btn-sm btn-outline-primary js-google-clave-sat";
        enlace.href = "https://www.google.com/";
        enlace.target = "_blank";
        enlace.rel = "noopener noreferrer";
        enlace.innerHTML = '<i class="bi bi-box-arrow-up-right" aria-hidden="true"></i> Buscar en Internet (Google)';
        enlace.setAttribute("aria-label", "Buscar clave SAT en Google en una pestaña nueva");

        const aviso = document.createElement("small");
        aviso.className = "text-muted text-end";
        aviso.textContent = "Búsqueda externa orientativa. Verifica la clave en el catálogo oficial del SAT.";
        contenedor.appendChild(enlace);
        contenedor.appendChild(aviso);
        grupoBusqueda.insertAdjacentElement("afterend", contenedor);

        // La URL se construye en el clic; incluye los últimos cambios sin guardar.
        enlace.addEventListener("click", function (evento) {
            const fila = botonOrigen ? botonOrigen.closest("tr.js-cotizador-cliente-row") : null;
            const celda = fila ? fila.querySelector(".cotizador-desc-cell") : null;
            const campoTitulo = celda ? (
                celda.querySelector('input[name="nombre_concepto"]') || celda.querySelector("strong")
            ) : null;
            const campoDescripcion = celda ? (
                celda.querySelector('textarea[name="descripcion"]') || celda.querySelector(".text-muted.small")
            ) : null;
            const titulo = normalizar(
                valorActual(campoTitulo) || (botonOrigen && botonOrigen.dataset.satSearchText) ||
                (document.getElementById("busquedaClaveSAT") || {}).value,
                160
            );
            const descripcion = normalizar(
                valorActual(campoDescripcion) || (botonOrigen && botonOrigen.dataset.satSearchDescription),
                300
            );
            const tipo = normalizar(botonOrigen && botonOrigen.dataset.satTipo, 30).toUpperCase();
            const clase = (tipo === "SERVICIO" || tipo === "MANO_OBRA") ? "servicio" : "producto";
            const consulta = normalizar(
                ["clave SAT c_ClaveProdServ", clase, titulo, descripcion].filter(Boolean).join(" "),
                520
            );

            if (!titulo && !descripcion) {
                evento.preventDefault();
                window.alert("No se encontró el título o la descripción de la partida.");
                return;
            }
            enlace.href = "https://www.google.com/search?q=" + encodeURIComponent(consulta);
        });
    }

    function iniciar() {
        instalarBotonesDePartidas();
        instalarBusquedaGoogle();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", iniciar);
    } else {
        iniciar();
    }
})();
