(function () {
    "use strict";

    const form = document.querySelector("[data-prefactura-form]");
    if (!form || form.dataset.facturadorInicializado === "1") return;
    form.dataset.facturadorInicializado = "1";

    const list = form.querySelector("[data-conceptos-list]");
    const template = form.querySelector("[data-concepto-template]");
    const totalForms = form.querySelector("[name='conceptos-TOTAL_FORMS']");
    const integerFormat = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 0 });
    const dialog = form.querySelector("[data-concepto-dialog]");
    const editorSlot = dialog && dialog.querySelector("[data-editor-slot]");
    const dialogError = dialog && dialog.querySelector("[data-dialog-error]");
    let editingRow = null;
    let editorSnapshot = null;
    let editingNewRow = false;

    function campo(row, name) {
        return row.querySelector(`[name$='-${name}']`) ||
            (editingRow === row && editorSlot
                ? editorSlot.querySelector(`[name$='-${name}']`)
                : null);
    }

    function decimalMicroUnits(input) {
        if (!input) return 0n;
        const normalized = String(input.value || "").trim().replace(",", ".");
        if (!/^\d+(?:\.\d{0,6})?$/.test(normalized)) return 0n;
        const [integer, decimals = ""] = normalized.split(".");
        const value = BigInt(integer) * 1000000n + BigInt((decimals + "000000").slice(0, 6));
        return value > 0n ? value : 0n;
    }

    function amountCents(row) {
        const quantity = decimalMicroUnits(campo(row, "cantidad"));
        const unitPrice = decimalMicroUnits(campo(row, "valor_unitario"));
        const divisor = 10000000000n;
        return (quantity * unitPrice + divisor / 2n) / divisor;
    }

    function formatCents(cents) {
        const pesos = cents / 100n;
        const fraction = String(cents % 100n).padStart(2, "0");
        return `$${integerFormat.format(pesos)}.${fraction}`;
    }

    function activeRows() {
        if (!list) return [];
        return Array.from(list.querySelectorAll("[data-concepto-row]")).filter((row) => !row.hidden);
    }

    function updateTotals() {
        let subtotal = 0n;
        activeRows().forEach((row) => {
            const amount = amountCents(row);
            subtotal += amount;
            const output = row.querySelector("[data-concepto-importe]");
            if (output) output.textContent = formatCents(amount);
        });
        // IVA 16 % agregado: redondear una sola vez, igual que Ventas y Django.
        const iva = (subtotal * 16n + 50n) / 100n;
        const total = subtotal + iva;
        const subtotalOutput = form.querySelector("[data-prefactura-subtotal]");
        const ivaOutput = form.querySelector("[data-prefactura-iva]");
        const totalOutput = form.querySelector("[data-prefactura-total]");
        if (subtotalOutput) subtotalOutput.textContent = formatCents(subtotal);
        if (ivaOutput) ivaOutput.textContent = formatCents(iva);
        if (totalOutput) totalOutput.textContent = formatCents(total);
    }

    function renumber() {
        activeRows().forEach((row, index) => {
            const label = row.querySelector("[data-concepto-numero]");
            const remove = row.querySelector("[data-remove-concepto]");
            const edit = row.querySelector("[data-editar-concepto]");
            if (label) label.textContent = String(index + 1);
            if (remove) remove.setAttribute("aria-label", `Retirar concepto ${index + 1}`);
            if (edit) edit.setAttribute("aria-label", `Editar concepto ${index + 1}`);
            renderRow(row);
        });
        updateTotals();
    }

    function updateEmitter() {
        const select = form.querySelector("[name='configuracion_emisor']");
        const summary = form.querySelector("[data-emisor-resumen]");
        if (!select || !summary) return;
        const selected = select.options[select.selectedIndex];
        summary.textContent = selected && selected.value
            ? selected.textContent.trim()
            : "Selecciona una configuración fiscal vigente";
    }

    function receiverData() {
        const node = document.getElementById("prefactura-receptores-fiscales");
        if (!node) return {};
        try {
            return JSON.parse(node.textContent || "{}");
        } catch (error) {
            return {};
        }
    }

    const receivers = receiverData();
    function updateReceiver() {
        const select = form.querySelector("[name='cliente']");
        const status = form.querySelector("[data-receptor-status]");
        if (!select) return;
        const data = receivers[String(select.value)] || null;
        const defaults = {
            razon_social: select.value ? "Sin versión fiscal vigente" : "Selecciona un cliente",
            rfc: "—",
            regimen_fiscal: "—",
            codigo_postal_fiscal: "—",
            correo_facturacion: "—",
            domicilio_fiscal: "—",
        };
        Object.entries(data || defaults).forEach(([key, value]) => {
            const output = form.querySelector(`[data-receptor-field='${key}']`);
            if (output) output.textContent = value || "—";
        });
        if (status) {
            status.textContent = data
                ? `Versión fiscal ${data.version} vigente; se validará nuevamente al guardar.`
                : (select.value
                    ? "Este cliente no tiene una versión fiscal vigente disponible."
                    : "La versión fiscal será validada al guardar.");
            status.classList.toggle("is-warning", Boolean(select.value && !data));
        }
    }

    // Búsqueda SAT diferida. Solo se envía la PK seleccionada, validada en Django.
    // Las sugerencias son un popover fijo fuera de la tabla, para evitar el recorte
    // provocado por su contenedor con overflow-x:auto.
    const satEndpoint = form.dataset.satSearchUrl;
    const satPopover = document.createElement("div");
    satPopover.className = "finanzas-sat-popover";
    satPopover.id = "finanzas-sat-popover";
    satPopover.setAttribute("role", "listbox");
    satPopover.hidden = true;
    (dialog || document.body).appendChild(satPopover);
    let satInput = null;
    let satTimer = null;
    let satRequest = null;
    let satSequence = 0;
    let satItems = [];
    let satHighlighted = -1;

    function satHidden(input) {
        const row = input.closest("[data-concepto-row]") || editingRow;
        return row ? row.querySelector("[name$='-clave_sat_catalogo']") : null;
    }

    function satMessage(input, message, invalid = false) {
        const row = input.closest("[data-concepto-row]") || editingRow;
        const text = row && (row.querySelector("[data-sat-selected]") ||
            (editingRow === row && editorSlot ? editorSlot.querySelector("[data-sat-selected]") : null));
        if (text) {
            text.textContent = message;
            text.classList.toggle("is-warning", invalid);
        }
    }

    function satStopPending() {
        clearTimeout(satTimer);
        satTimer = null;
        if (satRequest) satRequest.abort();
        satRequest = null;
        satSequence += 1;
    }

    function satClose() {
        if (satInput) satInput.setAttribute("aria-expanded", "false");
        satPopover.hidden = true;
        satInput = null;
        satItems = [];
        satHighlighted = -1;
    }

    function satPosition() {
        if (satPopover.hidden || !satInput || !satInput.isConnected) return;
        const rect = satInput.getBoundingClientRect();
        if (rect.bottom < 0 || rect.top > window.innerHeight) {
            satClose();
            return;
        }
        const below = window.innerHeight - rect.bottom;
        const above = rect.top;
        const up = below < 190 && above > below;
        const maxHeight = Math.max(90, Math.min(285, (up ? above : below) - 12));
        const width = Math.max(220, Math.min(rect.width, window.innerWidth - 20));
        satPopover.style.width = `${width}px`;
        satPopover.style.maxHeight = `${maxHeight}px`;
        satPopover.style.left = `${Math.max(10, Math.min(rect.left, window.innerWidth - width - 10))}px`;
        satPopover.style.top = up ? "auto" : `${rect.bottom + 4}px`;
        satPopover.style.bottom = up ? `${window.innerHeight - rect.top + 4}px` : "auto";
    }

    function satShow(input) {
        if (satInput && satInput !== input) satInput.setAttribute("aria-expanded", "false");
        satInput = input;
        satPopover.hidden = false;
        input.setAttribute("aria-controls", satPopover.id);
        input.setAttribute("aria-expanded", "true");
        satPosition();
    }

    function satStatus(input, message) {
        satItems = [];
        satHighlighted = -1;
        satPopover.replaceChildren();
        const status = document.createElement("div");
        status.className = "finanzas-sat-popover__status";
        status.textContent = message;
        satPopover.appendChild(status);
        satShow(input);
    }

    function satPick(item) {
        if (!satInput) return;
        const input = satInput;
        const hidden = satHidden(input);
        if (!hidden || !item.id) return;
        satStopPending();
        hidden.value = String(item.id);
        input.value = item.clave;
        satMessage(input, item.descripcion);
        satClose();
        input.focus();
    }

    function satRender(input, results) {
        satItems = results;
        satHighlighted = -1;
        satPopover.replaceChildren();
        if (!results.length) {
            satStatus(input, "Sin coincidencias vigentes. Prueba otra descripción o código.");
            return;
        }
        results.forEach((item, index) => {
            const option = document.createElement("button");
            option.type = "button";
            option.className = "finanzas-sat-popover__item";
            option.setAttribute("role", "option");
            option.setAttribute("aria-selected", "false");
            const code = document.createElement("strong");
            code.textContent = item.clave;
            const description = document.createElement("span");
            description.textContent = item.descripcion + (item.motivo ? " · " + item.motivo : "");
            option.disabled = !item.id;
            option.append(code, description);
            option.addEventListener("click", () => satPick(item));
            satPopover.appendChild(option);
        });
        satShow(input);
    }

    function satHighlight(index) {
        if (!satItems.length) return;
        const direction = index < satHighlighted ? -1 : 1;
        let next = (index + satItems.length) % satItems.length;
        for (let n = 0; n < satItems.length && !satItems[next].id; n++) {
            next = (next + direction + satItems.length) % satItems.length;
        }
        if (!satItems[next].id) return;
        satHighlighted = next;
        Array.from(satPopover.querySelectorAll("[role='option']")).forEach((node, i) => {
            const selected = i === satHighlighted;
            node.classList.toggle("is-highlighted", selected);
            node.setAttribute("aria-selected", selected ? "true" : "false");
            if (selected) node.scrollIntoView({ block: "nearest" });
        });
    }

    function satSearch(input, inteligente = false) {
        satStopPending();
        satClose();
        const hidden = satHidden(input);
        if (hidden) hidden.value = "";
        const query = input.value.trim();
        satMessage(input, query.length < 2
            ? "Escribe al menos 2 caracteres y selecciona una clave"
            : "Selecciona una coincidencia válida del catálogo", query.length >= 2);
        if (query.length < 2 || !satEndpoint) return;
        const serial = satSequence;
        satTimer = setTimeout(async () => {
            if (!input.isConnected || serial !== satSequence) return;
            satStatus(input, inteligente ? "Buscando coincidencias inteligentes..." : "Buscando claves SAT...");
            const controller = new AbortController();
            satRequest = controller;
            try {
                const url = new URL(satEndpoint, window.location.href);
                url.searchParams.set("q", query);
                url.searchParams.set("origen", "independiente");
                if (inteligente) {
                    url.searchParams.set("modo", "inteligente");
                    const description = campo(editingRow, "descripcion");
                    if (description) url.searchParams.set("descripcion", description.value.slice(0, 2000));
                }
                const response = await fetch(url.toString(), {
                    method: "GET", credentials: "same-origin", cache: "no-store",
                    headers: { "Accept": "application/json" }, signal: controller.signal,
                });
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                const payload = await response.json();
                if (serial !== satSequence || input !== satInput) return;
                const found = Array.isArray(payload.results) ? payload.results : [];
                // La clave exacta también requiere confirmación explícita.
                satRender(input, found);
            } catch (error) {
                if (error.name !== "AbortError" && serial === satSequence && input === satInput) {
                    satStatus(input, "No se pudo consultar el catálogo. Intenta nuevamente.");
                }
            } finally {
                if (satRequest === controller) satRequest = null;
            }
        }, 280);
    }

    // Evita que el blur cierre el menú antes del click de selección.
    satPopover.addEventListener("mousedown", (event) => event.preventDefault());
    form.addEventListener("keydown", function (event) {
        if (!event.target.matches("[data-sat-search]")) return;
        const input = event.target;
        if (event.key === "Escape") {
            if (satInput === input) { event.preventDefault(); satStopPending(); satClose(); }
        } else if (event.key === "ArrowDown" && satInput === input && satItems.length) {
            event.preventDefault(); satHighlight(satHighlighted + 1);
        } else if (event.key === "ArrowUp" && satInput === input && satItems.length) {
            event.preventDefault(); satHighlight(satHighlighted - 1);
        } else if (event.key === "Enter") {
            event.preventDefault();
            if (satInput === input && satHighlighted >= 0) satPick(satItems[satHighlighted]);
        }
    });
    document.addEventListener("click", function (event) {
        if (satInput && !satPopover.contains(event.target) && event.target !== satInput && !event.target.closest("[data-sat-inteligente]")) {
            satStopPending(); satClose();
        }
    });
    document.addEventListener("scroll", satPosition, true);
    window.addEventListener("resize", satPosition);

    function normalizarUnidad(value) {
        return String(value || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toUpperCase().replace(/[. ]/g, "");
    }

    function filtrarUnidades(input) {
        const picker = input.closest("[data-unidad-picker]");
        if (!picker) return;
        const select = picker.querySelector("[name$='-unidad_sat_catalogo']");
        const help = picker.querySelector("[data-unidad-ayuda]");
        const results = picker.querySelector("[data-unidad-resultados]");
        const summary = picker.querySelector("[data-unidad-resumen]");
        select.classList.add("d-none");
        summary.textContent = select.value ? valorSelect(select) : "Seleccionar unidad SAT";
        const query = normalizarUnidad(input.value.trim());
        const aliases = JSON.parse(select.dataset.unidadAliases || "{}");
        const suggested = Object.prototype.hasOwnProperty.call(aliases, query) ? aliases[query] : null;
        const matches = Array.from(select.options).filter(option => {
            const code = option.textContent.trim().split(" - ")[0];
            return option.value && (!query || normalizarUnidad(option.textContent).includes(query) || code === suggested);
        });
        const priority = option => {
            const code = normalizarUnidad(option.textContent.trim().split(" - ")[0]);
            return query && (code === query || code === suggested) ? 0 : option.selected ? 1 : 2;
        };
        matches.sort((a,b) => priority(a) - priority(b));
        const fragment = document.createDocumentFragment();
        matches.slice(0, 50).forEach(option => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "list-group-item list-group-item-action text-start py-2";
            button.dataset.unidadElegir = option.value;
            button.textContent = option.textContent.trim();
            if (option.selected) {
                button.classList.add("active");
                button.setAttribute("aria-current", "true");
            }
            fragment.appendChild(button);
        });
        results.replaceChildren(fragment);
        help.textContent = !matches.length ? "Sin coincidencias. No se modificó tu selección."
            : matches.length > 50 ? `50 de ${matches.length} coincidencias. Refina la búsqueda.`
            : `${matches.length} coincidencias. Selecciona una unidad.`;
    }

    function resumenValor(row, key, value) {
        const node = row.querySelector(`[data-resumen-${key}]`);
        if (node) node.textContent = value;
    }

    function valorSelect(select) {
        if (!select || !select.value) return "—";
        const option = select.options[select.selectedIndex];
        return option && option.textContent.trim() && option.value
            ? option.textContent.trim() : "—";
    }

    function formatQuantity(value) {
        const n = Number(String(value || "").replace(",", "."));
        return Number.isFinite(n) && n > 0
            ? new Intl.NumberFormat("es-MX", { maximumFractionDigits: 6 }).format(n) : "—";
    }

    function renderRow(row) {
        const satId = campo(row, "clave_sat_catalogo");
        const satText = (editingRow === row ? editorSlot : row).querySelector("[data-sat-search]");
        const sat = satId && satId.value && satText ? satText.value.trim() : "";
        const descripcion = (campo(row, "descripcion") || {}).value || "";
        const quantity = (campo(row, "cantidad") || {}).value || "";
        const price = (campo(row, "valor_unitario") || {}).value || "";
        const priceMicro = decimalMicroUnits(campo(row, "valor_unitario"));
        const iva = campo(row, "tratamiento_fiscal");
        resumenValor(row, "sat", sat || "—");
        resumenValor(row, "descripcion", descripcion.trim() || "Sin capturar");
        resumenValor(row, "cantidad", formatQuantity(quantity));
        resumenValor(row, "unidad", valorSelect(campo(row, "unidad_sat_catalogo")));
        resumenValor(row, "precio", priceMicro > 0n ? formatCents((priceMicro + 5000n) / 10000n) : "—");
        resumenValor(row, "iva", iva && iva.value === "IVA_16" ? "16 %" : "—");
        row.classList.toggle("is-concept-incomplete", !sat || !descripcion.trim());
        row.classList.toggle("is-concept-error", Boolean(row.querySelector(".invalid-feedback, .alert-danger")));
    }

    function capturarEstado(row, fields) {
        return {
            inputs: Array.from(fields.querySelectorAll("input,select,textarea")).map(input => ({
                element: input, value: input.value, checked: input.checked,
            })),
            satId: (campo(row, "clave_sat_catalogo") || {}).value || "",
        };
    }

    function abrirEditor(row, isNew = false) {
        if (!dialog || !editorSlot || !row || editingRow) return;
        const fields = row.querySelector("[data-concepto-fieldstore]");
        if (!fields) return;
        editingRow = row;
        editingNewRow = isNew;
        editorSnapshot = capturarEstado(row, fields);
        const unitSearch = fields.querySelector("[data-unidad-buscar]");
        if (unitSearch) { unitSearch.value = ""; unitSearch.closest("[data-unidad-picker]").open = false; filtrarUnidades(unitSearch); }
        fields.hidden = false;
        editorSlot.appendChild(fields);
        if (dialogError) { dialogError.hidden = true; dialogError.textContent = ""; }
        const number = row.querySelector("[data-concepto-numero]");
        dialog.querySelector("#finanzas-v2-dialog-title").textContent =
            `${isNew ? "Agregar" : "Editar"} concepto ${number ? number.textContent : ""}`;
        dialog.showModal();
        const focus = fields.querySelector("[data-sat-search]");
        if (focus) focus.focus();
    }

    function validarEditor() {
        const input = editorSlot.querySelector("[data-sat-search]");
        const key = campo(editingRow, "clave_sat_catalogo");
        const description = campo(editingRow, "descripcion");
        const qty = campo(editingRow, "cantidad");
        const price = campo(editingRow, "valor_unitario");
        const unit = campo(editingRow, "unidad_sat_catalogo");
        const vat = campo(editingRow, "tratamiento_fiscal");
        if (!key || !key.value || !input || !input.value.trim()) return "Selecciona una Clave SAT válida de las sugerencias.";
        if (!description || !description.value.trim()) return "Escribe la descripción del concepto.";
        if (decimalMicroUnits(qty) <= 0n) return "La cantidad debe ser mayor que cero (hasta 6 decimales).";
        if (!unit || !unit.value) return "Selecciona una unidad SAT.";
        if (decimalMicroUnits(price) <= 0n) return "El precio unitario debe ser mayor que cero (hasta 6 decimales).";
        if (!vat || vat.value !== "IVA_16") return "Selecciona un tratamiento fiscal habilitado.";
        return "";
    }

    function cerrarEditor(save = false) {
        if (!editingRow) return;
        const row = editingRow;
        const fields = editorSlot.querySelector("[data-concepto-fieldstore]");
        satStopPending(); satClose();
        if (!save && editorSnapshot) {
            editorSnapshot.inputs.forEach(({element, value, checked}) => {
                element.value = value;
                if (element.type === "checkbox" || element.type === "radio") element.checked = checked;
            });
            const key = campo(row, "clave_sat_catalogo");
            if (key) key.value = editorSnapshot.satId;
        }
        if (fields) {
            const unitSearch = fields.querySelector("[data-unidad-buscar]");
            if (unitSearch) { unitSearch.value = ""; unitSearch.closest("[data-unidad-picker]").open = false; filtrarUnidades(unitSearch); }
            fields.hidden = true;
            row.querySelector("[data-concepto-fieldhome]").appendChild(fields);
        }
        if (!save && editingNewRow) {
            const del = row.querySelector("input[name$='-DELETE']");
            if (del) del.checked = true;
            row.hidden = true;
        }
        editingRow = null;
        editingNewRow = false;
        editorSnapshot = null;
        if (dialog.open) dialog.close();
        renumber();
    }

    if (dialog) {
        dialog.addEventListener("cancel", function (event) {
            event.preventDefault(); cerrarEditor(false);
        });
        dialog.addEventListener("close", function () {
            if (editingRow) cerrarEditor(false);
        });
    }

    form.addEventListener("submit", function (event) {
        if (editingRow) {
            event.preventDefault();
            if (dialogError) {
                dialogError.textContent = "Guarda o cancela los cambios del concepto antes de guardar la prefactura.";
                dialogError.hidden = false;
            }
        }
    });

    form.addEventListener("click", function (event) {
        const unitChoice = event.target.closest("[data-unidad-elegir]");
        if (unitChoice) {
            const picker = unitChoice.closest("[data-unidad-picker]");
            const select = picker.querySelector("[name$='-unidad_sat_catalogo']");
            const value = unitChoice.dataset.unidadElegir;
            if (!Array.from(select.options).some(option => option.value === value && !option.disabled)) return;
            select.value = value;
            select.dispatchEvent(new Event("change", {bubbles:true}));
            const search = picker.querySelector("[data-unidad-buscar]");
            search.value = "";
            filtrarUnidades(search);
            picker.open = false;
            picker.querySelector("summary").focus();
            return;
        }
        if (event.target.closest("[data-sat-inteligente]")) {
            if (!editingRow) return;
            const input = editorSlot.querySelector("[data-sat-search]");
            const description = campo(editingRow, "descripcion");
            if (!input) return;
            // No borrar una clasificación existente al pedir recomendaciones.
            const hidden = satHidden(input);
            if (hidden && hidden.value) {
                satMessage(input, "Para buscar otra clave, modifica primero el texto de búsqueda.");
                return;
            }
            if (!input.value.trim() && description) input.value = description.value.trim().slice(0, 80);
            satSearch(input, true);
            return;
        }
        if (event.target.closest("[data-guardar-concepto]")) {
            if (!editingRow) return;
            const error = validarEditor();
            if (error) {
                if (dialogError) { dialogError.textContent = error; dialogError.hidden = false; }
                return;
            }
            cerrarEditor(true);
            return;
        }
        if (event.target.closest("[data-cancelar-edicion]")) {
            cerrarEditor(false);
            return;
        }
        const edit = event.target.closest("[data-editar-concepto]");
        if (edit) { abrirEditor(edit.closest("[data-concepto-row]")); return; }

        const add = event.target.closest("[data-add-concepto]");
        if (add && template && totalForms && list) {
            const index = Number(totalForms.value);
            list.insertAdjacentHTML("beforeend", template.innerHTML
                .replaceAll("__prefix__", String(index))
                .replaceAll("__NUM__", String(index + 1)));
            totalForms.value = String(index + 1);
            renumber();
            const newRow = Array.from(list.querySelectorAll("[data-concepto-row]")).at(-1);
            abrirEditor(newRow, true);
            return;
        }

        const remove = event.target.closest("[data-remove-concepto]");
        if (!remove) return;
        const row = remove.closest("[data-concepto-row]");
        const deleteInput = row && row.querySelector("input[name$='-DELETE']");
        if (deleteInput) {
            deleteInput.checked = true;
            row.hidden = true;
            if (satInput && row.contains(satInput)) { satStopPending(); satClose(); }
        }
        renumber();
    });

    form.addEventListener("toggle", function (event) {
        const picker = event.target;
        if (picker.matches("[data-unidad-picker]") && picker.open) {
            const search = picker.querySelector("[data-unidad-buscar]");
            filtrarUnidades(search);
            search.focus();
        }
    }, true);
    form.addEventListener("keydown", function (event) {
        const picker = event.target.closest("[data-unidad-picker]");
        if (!picker || !picker.open) return;
        if (event.key === "Enter" && event.target.matches("[data-unidad-buscar]")) event.preventDefault();
        if (event.key === "Escape") {
            event.preventDefault(); event.stopPropagation();
            picker.open = false; picker.querySelector("summary").focus();
        }
    });

    form.addEventListener("input", function (event) {
        if (event.target.matches("[name$='-cantidad'], [name$='-valor_unitario']")) {
            updateTotals();
        }
        if (event.target.matches("[data-sat-search]")) satSearch(event.target);
        if (event.target.matches("[data-unidad-buscar]")) filtrarUnidades(event.target);
    });

    form.addEventListener("change", function (event) {
        if (event.target.matches("[name='configuracion_emisor']")) updateEmitter();
        if (event.target.matches("[name='cliente']")) updateReceiver();
    });

    document.addEventListener("finanzas:receptor-guardado", event => {
        const data = event.detail;
        receivers[String(data.cliente)] = data;
        updateReceiver();
    });
    updateEmitter();
    updateReceiver();
    renumber();
    const invalidRow = Array.from(list.querySelectorAll("[data-concepto-row]"))
        .find(row => row.querySelector(".invalid-feedback, .alert-danger"));
    if (invalidRow) abrirEditor(invalidRow);
}());
