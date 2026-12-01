/* Proyectos / Resultado de Almacén UI 2.0
   La búsqueda y los filtros sólo ocultan filas; no alteran los formularios POST. */
(function () {
  "use strict";
  function normalizar(value) {
    return String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
  }
  function iniciar(pagina) {
    if (pagina.dataset.proyResultadoIniciado === "1") return;
    const buscador = pagina.querySelector(".proy-ra-search-input");
    const tabla = pagina.querySelector(".proy-ra-table");
    const filtroModal = pagina.querySelector(".proy-ra-filters-modal");
    if (!buscador || !tabla || !filtroModal) return;
    pagina.dataset.proyResultadoIniciado = "1";
    const filas = Array.from(tabla.querySelectorAll(".proy-ra-row"));
    const vacio = tabla.querySelector(".proy-ra-no-results");
    const contador = pagina.querySelector(".proy-ra-visible");
    const btnLimpiar = pagina.querySelector(".proy-ra-clean");
    const insignia = pagina.querySelector(".proy-ra-filter-counter");
    const revision = filtroModal.querySelector('[name="revision"]');
    const compra = filtroModal.querySelector('[name="compra"]');
    const faltante = filtroModal.querySelector('[name="faltante"]');
    const aplicar = filtroModal.querySelector(".proy-ra-filter-apply");
    const restablecer = filtroModal.querySelector(".proy-ra-filter-reset");
    let actuales = { revision: "todos", compra: "todos", faltante: "todos" };

    function actualizar() {
      const consulta = normalizar(buscador.value);
      let visibles = 0;
      for (const fila of filas) {
        const texto = normalizar(fila.dataset.search);
        const coincide = (!consulta || texto.includes(consulta)) &&
          (actuales.revision === "todos" || fila.dataset.revision === actuales.revision) &&
          (actuales.compra === "todos" || fila.dataset.compra === actuales.compra) &&
          (actuales.faltante === "todos" || fila.dataset.faltante === actuales.faltante);
        fila.hidden = !coincide;
        if (coincide) visibles++;
      }
      if (vacio) vacio.hidden = visibles !== 0;
      if (contador) contador.textContent = `${visibles} de ${filas.length} materiales visibles`;
      const activos = [actuales.revision, actuales.compra, actuales.faltante].filter(x => x !== "todos").length;
      if (insignia) { insignia.hidden = activos === 0; insignia.textContent = String(activos); }
      if (btnLimpiar) btnLimpiar.hidden = !consulta && activos === 0;
    }
    buscador.addEventListener("input", actualizar);
    if (aplicar) aplicar.addEventListener("click", function () {
      actuales = { revision: revision.value, compra: compra.value, faltante: faltante.value };
      actualizar();
    });
    if (restablecer) restablecer.addEventListener("click", function () {
      revision.value = "todos";
      compra.value = "todos";
      faltante.value = "todos";
      actuales = { revision: "todos", compra: "todos", faltante: "todos" };
      actualizar();
    });
    if (btnLimpiar) btnLimpiar.addEventListener("click", function () {
      buscador.value = "";
      revision.value = "todos";
      compra.value = "todos";
      faltante.value = "todos";
      actuales = { revision: "todos", compra: "todos", faltante: "todos" };
      actualizar();
      buscador.focus();
    });
    actualizar();
  }
  function iniciarTodo() {
    document.querySelectorAll(".proy-resultado-ui2").forEach(iniciar);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciarTodo);
  else iniciarTodo();
  document.addEventListener("sipres:tab-loaded", iniciarTodo);
  document.addEventListener("worktabs:loaded", iniciarTodo);
})();
