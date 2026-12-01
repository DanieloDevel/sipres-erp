/* UI 2.0 de Programar servicio: presentación solamente, sin alterar POST ni disponibilidad. */
(function () {
  "use strict";
  function normalize(text) {
    return String(text || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es-MX");
  }
  function init(page) {
    if (page.dataset.visitaUi2Ready === "1") return;
    page.dataset.visitaUi2Ready = "1";
    const form = page.querySelector(".visita-programacion-form");
    if (!form) return; // en modo solo lectura no se altera nada
    const groups = ["responsables", "adicionales"];
    function getCards(group) {
      const container = form.querySelector('[data-visita-group="' + group + '"]');
      return container ? Array.from(container.querySelectorAll(".js-trabajador-card")) : [];
    }
    function updateSearch(group) {
      const search = form.querySelector('[data-visita-search="' + group + '"]');
      const output = form.querySelector('[data-visita-visible="' + group + '"]');
      const empty = form.querySelector('[data-visita-empty="' + group + '"]');
      const cards = getCards(group);
      const term = normalize(search && search.value.trim());
      let visible = 0;
      cards.forEach(function (card) {
        const match = !term || normalize(card.textContent).includes(term);
        card.hidden = !match;
        if (match) visible += 1;
      });
      if (output) output.textContent = visible + " de " + cards.length + " visibles";
      if (empty) empty.hidden = cards.length === 0 || visible !== 0;
    }
    function updateSummary() {
      const responsables = getCards("responsables").filter(card => card.querySelector('input[type="checkbox"]:checked'));
      const adicionales = getCards("adicionales").filter(card => card.querySelector('input[type="checkbox"]:checked'));
      const n1 = form.querySelector("[data-visita-responsables-count]");
      const n2 = form.querySelector("[data-visita-adicionales-count]");
      if (n1) n1.textContent = String(responsables.length);
      if (n2) n2.textContent = String(adicionales.length);
      const summary = form.querySelector("[data-visita-responsables-resumen]");
      if (summary) {
        const names = responsables.map(card => (card.querySelector(".visita-technician-info strong") || {}).textContent || "").map(s => s.trim()).filter(Boolean);
        summary.textContent = names.length ? "Responsables: " + names.slice(0, 3).join(", ") + (names.length > 3 ? " y " + (names.length - 3) + " más" : "") : "Selecciona al menos un responsable técnico.";
      }
      const additionalCount = form.querySelector(".js-participantes-count");
      if (additionalCount) additionalCount.textContent = String(adicionales.length);
      const date = form.querySelector('#fecha_programada');
      const time = form.querySelector('#hora_programada');
      const dateOutput = form.querySelector('[data-visita-fecha-resumen]');
      const timeOutput = form.querySelector('[data-visita-hora-resumen]');
      if (dateOutput) {
        if (date && /^\d{4}-\d{2}-\d{2}$/.test(date.value)) {
          const [y,m,d] = date.value.split("-");
          dateOutput.textContent = "Fecha: " + d + "/" + m + "/" + y;
        } else dateOutput.textContent = "Fecha por definir";
      }
      if (timeOutput) timeOutput.textContent = time && time.value ? "Hora: " + time.value + " h" : "Horario por definir";
    }
    groups.forEach(function (group) {
      const search = form.querySelector('[data-visita-search="' + group + '"]');
      if (search) search.addEventListener("input", function () { updateSearch(group); });
      updateSearch(group);
    });
    form.addEventListener("change", function () { updateSummary(); });
    form.addEventListener("input", function (event) {
      if (event.target && (event.target.id === "fecha_programada" || event.target.id === "hora_programada")) updateSummary();
    });
    // El JS operativo existente puede actualizar disponibilidad de forma asíncrona.
    // Este script no bloquea checkboxes ni sustituye sus listeners.
    updateSummary();
  }
  function scan() { document.querySelectorAll(".programar-visita-page").forEach(init); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", scan, { once: true });
  else scan();
})();
