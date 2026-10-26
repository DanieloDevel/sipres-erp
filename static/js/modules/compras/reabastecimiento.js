(function () {
  "use strict";

  const form = document.getElementById("reabastecimiento-form");
  if (!form) return;
  const hidden = document.getElementById("id_partidas_json");
  const almacen = document.getElementById("id_almacen");
  const search = document.getElementById("producto-search");
  const status = document.getElementById("producto-search-status");
  const results = document.getElementById("producto-search-results");
  const list = document.getElementById("partidas-list");
  const empty = document.getElementById("partidas-empty");
  const count = document.getElementById("partidas-count");
  const template = document.getElementById("manual-template");
  let controller = null;
  let timer = null;
  let items = [];
  const newKey = () => (window.crypto && window.crypto.randomUUID)
    ? window.crypto.randomUUID()
    : `partida-${Date.now()}-${Math.random().toString(16).slice(2)}`;

  try {
    const restored = JSON.parse(hidden.value || "[]");
    if (Array.isArray(restored)) items = restored.map((item) => ({ ...item, key: item.key || newKey() }));
  } catch (_error) { items = []; }

  function serialize() {
    hidden.value = JSON.stringify(items.map(({ key, ...item }) => item));
    count.textContent = String(items.length);
    empty.hidden = items.length > 0;
  }

  function button(icon, label, className, handler) {
    const element = document.createElement("button");
    element.type = "button";
    element.className = className;
    element.setAttribute("aria-label", label);
    element.innerHTML = `<i class="bi ${icon}"></i>`;
    element.addEventListener("click", handler);
    return element;
  }

  function move(index, delta) {
    const target = index + delta;
    if (target < 0 || target >= items.length) return;
    [items[index], items[target]] = [items[target], items[index]];
    render();
  }

  function render() {
    list.replaceChildren();
    items.forEach((item, index) => {
      const card = document.createElement("div");
      card.className = "compras-partida card";
      const body = document.createElement("div");
      body.className = "card-body d-flex flex-column flex-lg-row gap-3 align-items-lg-center";
      const summary = document.createElement("div");
      summary.className = "flex-grow-1";
      const title = document.createElement("strong");
      title.textContent = item.producto_id ? `${item.codigo} · ${item.nombre || item.descripcion}` : "Material no catalogado";
      const description = document.createElement("div");
      description.className = "small text-muted";
      description.textContent = item.producto_id
        ? `${item.descripcion || "Sin descripción"} · Existencia actual: ${item.existencia || "0"} ${item.unidad_clave || ""}`
        : "Se solicitará sin crear un producto en el catálogo.";
      summary.append(title, description);

      const fields = document.createElement("div");
      fields.className = "row g-2 flex-grow-1";
      if (!item.producto_id) {
        const colDescription = document.createElement("div");
        colDescription.className = "col-md-6";
        const input = document.createElement("input");
        input.className = "form-control"; input.required = true; input.maxLength = 500;
        input.placeholder = "Descripción"; input.value = item.descripcion || "";
        input.addEventListener("input", () => { item.descripcion = input.value; serialize(); });
        colDescription.append(input); fields.append(colDescription);
        const colUnit = document.createElement("div");
        colUnit.className = "col-md-3";
        const unit = template.content.querySelector(".partida-unidad").cloneNode(true);
        unit.value = item.unidad_id || ""; unit.required = true;
        unit.addEventListener("change", () => { item.unidad_id = unit.value; item.unidad_clave = unit.selectedOptions[0]?.dataset.clave || ""; serialize(); });
        colUnit.append(unit); fields.append(colUnit);
      }
      const colQuantity = document.createElement("div");
      colQuantity.className = item.producto_id ? "col-md-5" : "col-md-3";
      const quantity = document.createElement("input");
      quantity.type = "number"; quantity.className = "form-control"; quantity.min = "0.01"; quantity.step = "0.01"; quantity.required = true;
      quantity.value = item.cantidad || "1";
      quantity.addEventListener("input", () => { item.cantidad = quantity.value; serialize(); });
      colQuantity.append(quantity); fields.append(colQuantity);

      const actions = document.createElement("div");
      actions.className = "btn-group";
      actions.append(
        button("bi-arrow-up", "Mover arriba", "btn btn-outline-secondary", () => move(index, -1)),
        button("bi-arrow-down", "Mover abajo", "btn btn-outline-secondary", () => move(index, 1)),
        button("bi-trash", "Quitar partida", "btn btn-outline-danger", () => { items.splice(index, 1); render(); })
      );
      body.append(summary, fields, actions); card.append(body); list.append(card);
    });
    serialize();
  }

  function addProduct(product) {
    if (items.some((item) => String(item.producto_id) === String(product.id))) {
      status.textContent = "Ese producto ya forma parte de la requisición.";
      return;
    }
    items.push({
      key: newKey(), producto_id: product.id, unidad_id: product.unidad_id,
      unidad_clave: product.unidad, codigo: product.codigo, nombre: product.nombre,
      descripcion: product.descripcion || product.nombre, existencia: product.existencia,
      cantidad: "1", observaciones: "",
    });
    render(); search.value = ""; results.replaceChildren(); status.textContent = "Producto agregado.";
  }

  async function performSearch() {
    const q = search.value.trim();
    results.replaceChildren();
    if (!almacen.value || q.length < 2) {
      status.textContent = "Selecciona el almacén y escribe al menos dos caracteres.";
      return;
    }
    if (controller) controller.abort();
    controller = new AbortController();
    status.textContent = "Buscando…";
    try {
      const url = new URL(form.dataset.searchUrl, window.location.origin);
      url.searchParams.set("q", q); url.searchParams.set("almacen", almacen.value);
      const response = await fetch(url, { signal: controller.signal, headers: { "X-Requested-With": "XMLHttpRequest" } });
      if (!response.ok) throw new Error("No se pudo consultar el catálogo.");
      const data = await response.json();
      status.textContent = data.resultados.length ? `${data.resultados.length} resultado(s).` : "Sin coincidencias.";
      data.resultados.forEach((product) => {
        const item = document.createElement("button");
        item.type = "button"; item.className = "list-group-item list-group-item-action d-flex gap-3 align-items-center";
        if (product.imagen) { const image = document.createElement("img"); image.src = product.imagen; image.alt = ""; image.className = "compras-producto-thumb"; item.append(image); }
        const text = document.createElement("span"); text.className = "flex-grow-1";
        const strong = document.createElement("strong"); strong.textContent = `${product.codigo} · ${product.nombre}`;
        const detail = document.createElement("small"); detail.className = "d-block text-muted"; detail.textContent = `${product.marca || ""} ${product.modelo || ""} · Disponible: ${product.existencia} ${product.unidad}`;
        text.append(strong, detail); item.append(text); item.addEventListener("click", () => addProduct(product)); results.append(item);
      });
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = error.message;
    }
  }

  search.addEventListener("input", () => { window.clearTimeout(timer); timer = window.setTimeout(performSearch, 250); });
  almacen.addEventListener("change", () => { results.replaceChildren(); status.textContent = "Escribe al menos dos caracteres para buscar."; });
  document.getElementById("agregar-manual").addEventListener("click", () => { items.push({ key: newKey(), producto_id: null, descripcion: "", unidad_id: "", unidad_clave: "", cantidad: "1", observaciones: "" }); render(); });
  form.addEventListener("submit", () => serialize());
  window.addEventListener("pageshow", () => { if (window.SiPREsLoader) window.SiPREsLoader.hide(); });
  render();
})();
