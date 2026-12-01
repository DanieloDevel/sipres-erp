(function () {
  "use strict";
  function iniciar() {
    const pagina = document.querySelector(".preparacion-page");
    if (!pagina || pagina.dataset.prepApartadosUI2 === "listo") return;
    pagina.dataset.prepApartadosUI2 = "listo";
    const input = pagina.querySelector("#prepBuscarPartidas");
    const estado = document.getElementById("prepFiltroEstado");
    const tipo = document.getElementById("prepFiltroTipo");
    const limpiar = document.getElementById("prepLimpiarFiltros");
    const contador = pagina.querySelector("#prepPartidasVisibles");
    const vacio = pagina.querySelector("#prepPartidasVacias");
    const filas = Array.from(pagina.querySelectorAll("tr[data-preparacion-detalle]"));

    function normalizar(valor) {
      return String(valor || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es-MX");
    }
    function aplicarFiltros() {
      const texto = normalizar(input?.value.trim());
      const valorEstado = estado?.value || "";
      const valorTipo = tipo?.value || "";
      let visibles = 0;
      for (const fila of filas) {
        const e = fila.dataset.estadoPreparacion || "";
        const t = fila.dataset.tipoPreparacion || "";
        const cumpleEstado = !valorEstado || (valorEstado === "OTRO" ? !["APARTADO", "PARCIAL", "PENDIENTE_MATERIAL"].includes(e) : e === valorEstado);
        const cumpleTipo = !valorTipo || (valorTipo === "OTRO" ? !["CONSUMIBLE", "RETORNABLE"].includes(t) : t === valorTipo);
        const cumpleTexto = !texto || normalizar(fila.textContent).includes(texto);
        const mostrar = cumpleEstado && cumpleTipo && cumpleTexto;
        fila.style.display = mostrar ? "" : "none";
        if (mostrar) visibles++;
      }
      if (contador) contador.textContent = `${visibles} de ${filas.length} visibles`;
      if (vacio) vacio.hidden = visibles !== 0 || filas.length === 0;
    }
    input?.addEventListener("input", aplicarFiltros);
    estado?.addEventListener("change", aplicarFiltros);
    tipo?.addEventListener("change", aplicarFiltros);
    limpiar?.addEventListener("click", function () {
      if (estado) estado.value = "";
      if (tipo) tipo.value = "";
      if (input) input.value = "";
      aplicarFiltros();
    });
    aplicarFiltros();

    const catalogo = document.getElementById("modalAgregarPreparacion");
    const resultadoCatalogo = document.getElementById("prepCatalogoVisibles");
    if (catalogo && resultadoCatalogo) {
      const items = Array.from(catalogo.querySelectorAll(".preparacion-producto-modal"));
      const actualizar = function () {
        const cuantos = items.filter(el => el.style.display !== "none").length;
        resultadoCatalogo.textContent = `${cuantos} de ${items.length} productos visibles`;
      };
      catalogo.querySelector("#buscarProductoPreparacion")?.addEventListener("input", actualizar);
      catalogo.querySelectorAll("[data-filtro]").forEach(el => el.addEventListener("click", actualizar));
      catalogo.addEventListener("shown.bs.modal", actualizar);
      actualizar();
    }
    const visor = document.getElementById("modalImagenPreparacion");
    const imagenGrande = visor?.querySelector("#prepImagenPrincipal");
    const titulo = visor?.querySelector("#prepImagenTitulo");
    if (visor && imagenGrande && window.bootstrap?.Modal) {
      const instancia = window.bootstrap.Modal.getOrCreateInstance(visor);
      const abrir = function (imagen) {
        const url = imagen.getAttribute("src");
        if (!url) return;
        imagenGrande.src = url;
        imagenGrande.alt = imagen.alt || "Imagen del material";
        if (titulo) titulo.textContent = imagen.alt || "Imagen del material";
        instancia.show();
      };
      pagina.querySelectorAll("img.js-prep-imagen").forEach(img => {
        img.addEventListener("click", () => abrir(img));
        img.addEventListener("keydown", event => {
          if (event.key === "Enter" || event.key === " ") { event.preventDefault(); abrir(img); }
        });
      });
      visor.addEventListener("hidden.bs.modal", () => { imagenGrande.removeAttribute("src"); });
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar, {once:true});
  else iniciar();
})();
