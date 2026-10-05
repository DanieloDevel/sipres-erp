(() => {
    const modal = document.getElementById("mapaRackModal");
    if (!modal || modal.dataset.inicializado === "1") return;
    modal.dataset.inicializado = "1";
    const producto = document.getElementById("mapaRackProducto");
    const destino = document.getElementById("mapaRackDestino");
    const ubicacion = document.getElementById("mapaRackUbicacion");
    const cantidad = document.getElementById("mapaRackCantidad");
    const cantidadGrupo = document.getElementById("mapaRackCantidadGrupo");
    const almacen = document.getElementById("mapaRackAlmacen");
    let disparadorActual = null;

    const cerrar = () => {
        modal.classList.remove("is-open");
        modal.setAttribute("aria-hidden", "true");
        document.body.classList.remove("mapa-rack-bloqueado");
        disparadorActual?.focus();
    };

    document.addEventListener("click", (evento) => {
        const boton = evento.target.closest(".js-abrir-mapa-rack");
        if (boton) {
            disparadorActual = boton;
            const mapa = (boton.dataset.mapa || "").toUpperCase();
            const zonaClave = (boton.dataset.zona || "").toUpperCase();
            modal.querySelectorAll("[data-mapa-lienzo]").forEach((lienzo) => {
                lienzo.hidden = lienzo.dataset.mapaLienzo !== mapa;
            });
            modal.querySelectorAll(".mapa-zona").forEach((zona) => zona.classList.toggle("is-active", zona.dataset.zona === zonaClave));
            producto.textContent = boton.dataset.producto || "Material seleccionado";
            almacen.textContent = boton.dataset.almacen || "GDS · Almacén";
            destino.textContent = boton.dataset.ubicacion || "Ubicación registrada";
            ubicacion.textContent = boton.dataset.ubicacion || "—";
            cantidad.textContent = boton.dataset.cantidad || "—";
            cantidadGrupo.hidden = !boton.dataset.cantidad;
            modal.classList.add("is-open");
            modal.setAttribute("aria-hidden", "false");
            document.body.classList.add("mapa-rack-bloqueado");
            modal.querySelector(".js-cerrar-mapa-rack")?.focus();
            return;
        }
        if (evento.target.closest(".js-cerrar-mapa-rack") || evento.target === modal) cerrar();
    });

    document.addEventListener("keydown", (evento) => {
        if (evento.key === "Escape" && modal.classList.contains("is-open")) cerrar();
    });
})();
