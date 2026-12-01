(function () {
  "use strict";

  const form = document.getElementById("reabastecimiento-form");
  if (!form) return;

  const hidden = document.getElementById("id_partidas_json");
  const almacenDestino = document.getElementById("id_almacen");
  const list = document.getElementById("partidas-list");
  const empty = document.getElementById("partidas-empty");
  const count = document.getElementById("partidas-count");
  const manualTemplate = document.getElementById("manual-template");
  const addManualButton = document.getElementById("agregar-manual");
  let items = [];

  const newKey = () => (window.crypto && window.crypto.randomUUID)
    ? window.crypto.randomUUID()
    : `partida-${Date.now()}-${Math.random().toString(16).slice(2)}`;

  try {
    const restored = JSON.parse(hidden.value || "[]");
    if (Array.isArray(restored)) {
      items = restored.map((item) => ({ ...item, key: item.key || newKey() }));
    }
  } catch (_error) {
    items = [];
  }

  function serialize() {
    hidden.value = JSON.stringify(items.map(({ key, ...item }) => item));
    count.textContent = `${items.length} ${items.length === 1 ? "partida" : "partidas"}`;
    empty.hidden = items.length > 0;
  }

  function iconButton(icon, label, className, handler) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = className;
    button.setAttribute("aria-label", label);
    const glyph = document.createElement("i");
    glyph.className = `bi ${icon}`;
    glyph.setAttribute("aria-hidden", "true");
    button.append(glyph);
    button.addEventListener("click", handler);
    return button;
  }

  function moveItem(index, delta) {
    const target = index + delta;
    if (target < 0 || target >= items.length) return;
    [items[index], items[target]] = [items[target], items[index]];
    renderItems();
  }

  function createQuantity(item) {
    const input = document.createElement("input");
    input.type = "number";
    input.className = "form-control";
    input.min = "0.01";
    input.step = "0.01";
    input.required = true;
    input.setAttribute("aria-label", "Cantidad requerida");
    input.value = item.cantidad || "1";
    input.addEventListener("input", () => {
      item.cantidad = input.value;
      serialize();
    });
    return input;
  }

  function renderItems() {
    list.replaceChildren();
    items.forEach((item, index) => {
      const row = document.createElement("div");
      row.className = "reabastecimiento-partida";

      const summary = document.createElement("div");
      summary.className = "reabastecimiento-partida__summary";
      const title = document.createElement("strong");
      title.textContent = item.producto_id
        ? `${item.codigo || "Producto"} · ${item.nombre || item.descripcion || "Material"}`
        : "Material no catalogado";
      const detail = document.createElement("small");
      detail.textContent = item.producto_id
        ? `${item.descripcion || "Sin descripción"} · Unidad: ${item.unidad_clave || "—"}`
        : "Se enviará como necesidad descriptiva; no crea un producto de Almacén.";
      const type = document.createElement("span");
      type.className = "reabastecimiento-partida__type";
      type.textContent = item.producto_id ? "CATALOGADO" : "DESCRIPTIVO";
      summary.append(title, detail, type);

      const fields = document.createElement("div");
      fields.className = "reabastecimiento-partida__fields";
      if (!item.producto_id) {
        fields.classList.add("reabastecimiento-partida__fields--manual");
        const description = document.createElement("input");
        description.type = "text";
        description.className = "form-control";
        description.required = true;
        description.maxLength = 500;
        description.placeholder = "Descripción del material";
        description.setAttribute("aria-label", "Descripción del material no catalogado");
        description.value = item.descripcion || "";
        description.addEventListener("input", () => {
          item.descripcion = description.value;
          serialize();
        });
        const unit = manualTemplate.content.querySelector(".partida-unidad").cloneNode(true);
        unit.value = item.unidad_id || "";
        unit.addEventListener("change", () => {
          item.unidad_id = unit.value;
          item.unidad_clave = unit.selectedOptions[0]?.dataset.clave || "";
          serialize();
        });
        fields.append(description, unit, createQuantity(item));
      } else {
        fields.append(createQuantity(item));
      }

      const actions = document.createElement("div");
      actions.className = "reabastecimiento-partida__actions";
      actions.append(
        iconButton("bi-arrow-up", "Mover arriba", "sipres-btn sipres-btn--secondary reabastecimiento-icon-button", () => moveItem(index, -1)),
        iconButton("bi-arrow-down", "Mover abajo", "sipres-btn sipres-btn--secondary reabastecimiento-icon-button", () => moveItem(index, 1)),
        iconButton("bi-trash", "Quitar partida", "sipres-btn sipres-btn--secondary reabastecimiento-icon-button reabastecimiento-icon-button--remove", () => {
          items.splice(index, 1);
          renderItems();
          refreshModalSelection();
        })
      );
      row.append(summary, fields, actions);
      list.append(row);
    });
    serialize();
  }

  function setModalMessage(modal, message) {
    const status = modal.querySelector("[data-product-status]");
    if (status) status.textContent = message;
  }

  function addProduct(product, modal) {
    if (!almacenDestino.value) {
      setModalMessage(modal, "Selecciona primero el almacén destino de la solicitud.");
      almacenDestino.focus();
      return false;
    }
    if (items.some((item) => String(item.producto_id) === String(product.id))) {
      setModalMessage(modal, "Ese producto ya forma parte de la requisición.");
      return false;
    }
    items.push({
      key: newKey(),
      producto_id: product.id,
      unidad_id: product.unidad_id,
      unidad_clave: product.unidad,
      codigo: product.codigo,
      nombre: product.nombre,
      descripcion: product.descripcion || product.nombre,
      existencia: product.existencia,
      cantidad: "1",
      observaciones: "",
    });
    renderItems();
    setModalMessage(modal, `${product.codigo} agregado. Puedes continuar seleccionando materiales.`);
    refreshModalSelection();
    return true;
  }

  function createText(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = value;
    return node;
  }

  function stockLabel(product) {
    if (product.estado_stock === "BAJO_MINIMO") return ["Bajo mínimo", "reabastecimiento-stock-badge reabastecimiento-stock-badge--low"];
    if (product.estado_stock === "SIN_EXISTENCIAS") return ["Sin existencias", "reabastecimiento-stock-badge reabastecimiento-stock-badge--empty"];
    if (product.estado_stock === "DISPONIBLE") return ["Disponible", "reabastecimiento-stock-badge reabastecimiento-stock-badge--ok"];
    return ["Consulta por almacén", "reabastecimiento-stock-badge reabastecimiento-stock-badge--neutral"];
  }

  function renderProduct(modal, product) {
    const row = document.createElement("article");
    row.className = "reabastecimiento-product-row";
    row.dataset.productId = String(product.id);

    const main = document.createElement("div");
    main.className = "reabastecimiento-product-main";
    main.append(
      createText("span", "reabastecimiento-product-code", product.codigo),
      createText("strong", "", product.nombre),
      createText("small", "", [product.marca, product.modelo, product.numero_parte].filter(Boolean).join(" · ") || product.descripcion || "Sin referencia adicional")
    );

    const meta = document.createElement("div");
    meta.className = "reabastecimiento-product-meta";
    meta.append(
      createText("strong", "", product.categoria || "Sin categoría"),
      createText("small", "", `Unidad: ${product.unidad || "—"}`),
      createText("small", "", product.racks?.length ? `Rack: ${product.racks.join(", ")}` : "Sin rack registrado")
    );

    const stock = document.createElement("div");
    stock.className = "reabastecimiento-product-stock";
    const available = product.existencia === null ? "—" : product.existencia;
    stock.append(
      createText("strong", "", `Disponible: ${available} ${product.unidad || ""}`),
      createText("small", "", product.minimo_configurado ? `Mínimo: ${product.stock_minimo}` : "Sin mínimo positivo configurado")
    );
    const badges = document.createElement("div");
    badges.className = "reabastecimiento-product-badges";
    const [label, badgeClass] = stockLabel(product);
    badges.append(createText("span", badgeClass, label));
    stock.append(badges);

    const button = document.createElement("button");
    button.type = "button";
    button.className = "sipres-btn sipres-btn--primary";
    button.textContent = "Seleccionar";
    button.dataset.selectProduct = String(product.id);
    const selected = items.some((item) => String(item.producto_id) === String(product.id));
    button.disabled = selected;
    if (selected) button.textContent = "Agregado";
    button.addEventListener("click", () => addProduct(product, modal));
    row.append(main, meta, stock, button);
    return row;
  }

  function setOptions(select, options, placeholder, current, valueKey, labelKey) {
    const fragment = document.createDocumentFragment();
    const first = document.createElement("option");
    first.value = "";
    first.textContent = placeholder;
    fragment.append(first);
    options.forEach((option) => {
      const node = document.createElement("option");
      node.value = typeof option === "object" ? option[valueKey] : option;
      node.textContent = typeof option === "object" ? option[labelKey] : option;
      fragment.append(node);
    });
    select.replaceChildren(fragment);
    select.value = current || "";
  }

  class ProductModalController {
    constructor(modal) {
      this.modal = modal;
      this.stockLow = modal.dataset.stockLow === "true";
      this.search = modal.querySelector("[data-product-search]");
      this.category = modal.querySelector("[data-product-category]");
      this.warehouse = modal.querySelector("[data-product-warehouse]");
      this.rack = modal.querySelector("[data-product-rack]");
      this.results = modal.querySelector("[data-product-results]");
      this.empty = modal.querySelector("[data-product-empty]");
      this.count = modal.querySelector("[data-product-count]");
      this.pageLabel = modal.querySelector("[data-product-page]");
      this.previous = modal.querySelector("[data-product-previous]");
      this.next = modal.querySelector("[data-product-next]");
      this.page = 1;
      this.pages = 0;
      this.timer = null;
      this.controller = null;
      this.sequence = 0;
      this.loadedFilters = false;
      this.bind();
    }

    bind() {
      this.modal.addEventListener("show.bs.modal", () => {
        this.warehouse.value = almacenDestino.value || this.warehouse.value;
        this.load(1);
      });
      this.search.addEventListener("input", () => {
        window.clearTimeout(this.timer);
        this.timer = window.setTimeout(() => this.load(1), 250);
      });
      [this.category, this.warehouse, this.rack].forEach((field) => {
        field.addEventListener("change", () => this.load(1));
      });
      this.modal.querySelector("[data-product-clear]").addEventListener("click", () => {
        this.search.value = "";
        this.category.value = "";
        this.rack.value = "";
        this.warehouse.value = almacenDestino.value || "";
        this.load(1);
      });
      this.previous.addEventListener("click", () => this.load(Math.max(1, this.page - 1)));
      this.next.addEventListener("click", () => this.load(Math.min(this.pages, this.page + 1)));
    }

    async load(page) {
      const warehouseValue = this.warehouse.value || almacenDestino.value;
      if (this.stockLow && !warehouseValue) {
        this.results.replaceChildren();
        this.empty.hidden = true;
        this.count.textContent = "0 productos";
        this.pageLabel.textContent = "0 de 0";
        setModalMessage(this.modal, "Selecciona un almacén para evaluar disponibilidad contra el mínimo.");
        return;
      }
      if (this.controller) this.controller.abort();
      this.controller = new AbortController();
      const requestSequence = ++this.sequence;
      const url = new URL(form.dataset.searchUrl, window.location.origin);
      url.searchParams.set("page", String(page));
      if (this.search.value.trim()) url.searchParams.set("q", this.search.value.trim());
      if (this.category.value) url.searchParams.set("categoria", this.category.value);
      if (warehouseValue) url.searchParams.set("almacen", warehouseValue);
      if (this.rack.value) url.searchParams.set("rack", this.rack.value);
      if (this.stockLow) url.searchParams.set("stock_bajo", "1");
      this.results.replaceChildren();
      this.empty.hidden = true;
      setModalMessage(this.modal, "Consultando catálogo…");
      try {
        const response = await fetch(url, {
          method: "GET",
          credentials: "same-origin",
          signal: this.controller.signal,
          headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" },
        });
        if (!response.ok) throw new Error("No fue posible consultar el catálogo.");
        const data = await response.json();
        if (requestSequence !== this.sequence) return;
        this.page = data.paginacion.pagina;
        this.pages = data.paginacion.paginas;
        const currentCategory = this.category.value;
        const currentWarehouse = warehouseValue;
        const currentRack = this.rack.value;
        setOptions(this.category, data.filtros.categorias, "Todas", currentCategory, "id", "nombre");
        setOptions(this.warehouse, data.filtros.almacenes, "Seleccionar", currentWarehouse, "id", "nombre");
        setOptions(this.rack, data.filtros.racks, "Todos", currentRack, "", "");
        data.resultados.forEach((product) => this.results.append(renderProduct(this.modal, product)));
        this.empty.hidden = data.resultados.length > 0;
        this.count.textContent = `${data.paginacion.total} producto${data.paginacion.total === 1 ? "" : "s"}`;
        this.pageLabel.textContent = data.paginacion.paginas
          ? `${data.paginacion.pagina} de ${data.paginacion.paginas}`
          : "0 de 0";
        this.previous.disabled = !data.paginacion.tiene_anterior;
        this.next.disabled = !data.paginacion.tiene_siguiente;
        setModalMessage(this.modal, data.requiere_almacen
          ? "Selecciona un almacén para evaluar mínimos."
          : data.resultados.length
            ? `Mostrando ${data.resultados.length} en esta página.`
            : "No hay coincidencias con los criterios seleccionados.");
      } catch (error) {
        if (error.name === "AbortError") return;
        this.results.replaceChildren();
        this.empty.hidden = false;
        setModalMessage(this.modal, error.message);
      }
    }

    refreshSelection() {
      this.results.querySelectorAll("[data-select-product]").forEach((button) => {
        const selected = items.some((item) => String(item.producto_id) === button.dataset.selectProduct);
        button.disabled = selected;
        button.textContent = selected ? "Agregado" : "Seleccionar";
      });
    }
  }

  const modalControllers = Array.from(document.querySelectorAll("[data-product-modal]"))
    .map((modal) => new ProductModalController(modal));

  function refreshModalSelection() {
    modalControllers.forEach((controller) => controller.refreshSelection());
  }

  addManualButton.addEventListener("click", () => {
    items.push({
      key: newKey(), producto_id: null, descripcion: "", unidad_id: "",
      unidad_clave: "", cantidad: "1", observaciones: "",
    });
    renderItems();
  });
  almacenDestino.addEventListener("change", () => {
    modalControllers.forEach((controller) => {
      controller.warehouse.value = almacenDestino.value;
      if (controller.modal.classList.contains("show")) controller.load(1);
    });
  });
  form.addEventListener("submit", serialize);
  window.addEventListener("pageshow", () => {
    if (window.SiPREsLoader) window.SiPREsLoader.hide();
  });
  renderItems();
})();
