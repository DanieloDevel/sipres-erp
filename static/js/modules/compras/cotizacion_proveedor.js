(function () {
  "use strict";
  const form = document.getElementById("cotizacion-proveedor-form");
  if (!form) return;
  const hidden = document.getElementById("id_partidas_json");
  const formatoNumero = new Intl.NumberFormat("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const dinero = (valor) => `${(document.getElementById("id_moneda")?.value || "MXN").toUpperCase()} $${formatoNumero.format(valor)}`;
  const numero = (id) => Number.parseFloat(document.getElementById(id)?.value || "0") || 0;
  function serializar() {
    hidden.value = JSON.stringify(Array.from(form.querySelectorAll(".propuesta-renglon"))
      .filter((row) => row.querySelector(".propuesta-incluir").checked)
      .map((row) => ({
        partida_id: row.dataset.partidaId,
        descripcion: row.querySelector(".propuesta-descripcion").value,
        cantidad: row.querySelector(".propuesta-cantidad").value,
        precio_unitario: row.querySelector(".propuesta-precio").value,
        tiempo_entrega: row.querySelector(".propuesta-entrega").value,
        disponible: row.querySelector(".propuesta-disponible").checked,
        es_alternativa: row.querySelector(".propuesta-alternativa").checked,
      })));
  }
  function actualizarResumen() {
    const subtotal = Array.from(form.querySelectorAll(".propuesta-renglon"))
      .filter((row) => row.querySelector(".propuesta-incluir").checked)
      .reduce((total, row) => total + (Number.parseFloat(row.querySelector(".propuesta-cantidad").value) || 0) * (Number.parseFloat(row.querySelector(".propuesta-precio").value) || 0), 0);
    const descuento = numero("id_descuento");
    const envio = numero("id_costo_envio");
    const otros = numero("id_otros_costos");
    const adicionales = envio + otros;
    const base = Math.max(0, subtotal - descuento);
    const tratamiento = document.getElementById("id_tratamiento_iva")?.value;
    const tasa = numero("id_tasa_iva") / 100;
    const ivaCosto = (importe, tratamientoCosto) => {
      if (tratamientoCosto === "ADICIONAL") return importe * tasa;
      if (tratamientoCosto === "INCLUIDO") return tasa > 0 ? importe * tasa / (1 + tasa) : 0;
      return 0;
    };
    let ivaProductos = 0;
    let total = base + adicionales;
    let ivaTexto = "Pendiente";
    if (tratamiento === "ADICIONAL") {
      ivaProductos = base * tasa;
      total += ivaProductos;
    } else if (tratamiento === "INCLUIDO") {
      ivaProductos = tasa > 0 ? base * tasa / (1 + tasa) : 0;
    }
    const tratamientoEnvio = document.getElementById("id_tratamiento_iva_envio")?.value;
    const tratamientoOtros = document.getElementById("id_tratamiento_iva_otros")?.value;
    const ivaEnvio = ivaCosto(envio, tratamientoEnvio);
    const ivaOtros = ivaCosto(otros, tratamientoOtros);
    if (tratamientoEnvio === "ADICIONAL") total += ivaEnvio;
    if (tratamientoOtros === "ADICIONAL") total += ivaOtros;
    const iva = ivaProductos + ivaEnvio + ivaOtros;
    if (tratamiento !== "NO_ESPECIFICADO") ivaTexto = dinero(iva);
    document.getElementById("resumen-subtotal").textContent = dinero(subtotal);
    document.getElementById("resumen-descuento").textContent = dinero(descuento);
    document.getElementById("resumen-adicionales").textContent = dinero(adicionales);
    document.getElementById("resumen-iva").textContent = ivaTexto;
    document.getElementById("resumen-final").textContent = dinero(total);
  }
  form.addEventListener("input", actualizarResumen);
  form.addEventListener("change", actualizarResumen);
  form.addEventListener("submit", () => {
    serializar();
    actualizarResumen();
  });
  serializar();
  actualizarResumen();
})();
