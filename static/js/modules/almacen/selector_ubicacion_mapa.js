document.addEventListener("DOMContentLoaded", function () {
    const selector = document.querySelector("[data-selector-ubicacion='true']");
    if (!selector || selector.dataset.selectorInicializado === "1") return;
    selector.dataset.selectorInicializado = "1";

    const byId = function (name, fallback) {
        return document.getElementById(selector.dataset[name] || fallback);
    };
    const escapeHtml = function (value) {
        return String(value || "")
            .replaceAll("&", "&amp;").replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;").replaceAll('"', "&quot;")
            .replaceAll("'", "&#039;");
    };
    const almacenSelect = byId("almacenSelectId", "id_almacen");
    const ubicacionInput = byId("ubicacionInputId", "id_ubicacion");
    const ubicacionResumen = byId("ubicacionResumenId", "ubicacionSeleccionada");
    const fallback = byId("fallbackId", "ubicacionFallback");
    const mapButton = byId("mapButtonId", "abrirSelectorMapa");
    const status = byId("statusId", "ubicacionSelectorStatus");
    const modal = document.getElementById("mapaRackModal");
    const selectorPanel = document.getElementById("mapaRackSelector");
    const zoneLabel = document.getElementById("mapaRackZonaSeleccionada");
    const spacesBox = document.getElementById("mapaRackEspacios");
    let initialLocation = selector.dataset.ubicacionInicial;
    const excludedLocation = String(selector.dataset.ubicacionExcluida || "");
    let locations = [];
    let zoneLocations = [];
    let warehouseCompany = "";

    if (!almacenSelect || !ubicacionInput || !fallback || !mapButton || !modal || !selectorPanel || !spacesBox) return;

    const setStatus = function (message, invalid) {
        if (!status) return;
        status.textContent = message || "";
        status.classList.toggle("text-danger", Boolean(invalid));
        status.classList.toggle("text-muted", !invalid);
    };
    const selectLocation = function (location) {
        if (String(location.id) === excludedLocation) {
            setStatus("La ubicación de destino debe ser diferente de la ubicación de origen.", true);
            return false;
        }
        ubicacionInput.value = location.id;
        if (ubicacionResumen) {
            ubicacionResumen.classList.add("is-selected");
            ubicacionResumen.innerHTML = `<i class="bi bi-geo-alt-fill"></i><span>${escapeHtml(location.etiqueta)}</span>`;
        }
        fallback.value = location.tiene_mapa ? "" : String(location.id);
        mapButton.dataset.mapa = location.mapa || "";
        mapButton.dataset.zona = location.zona || "";
        mapButton.dataset.almacen = location.etiqueta.split(" · ").slice(0, 2).join(" · ");
        mapButton.dataset.ubicacion = location.etiqueta;
        setStatus("Destino seleccionado.", false);
        return true;
    };
    const clearLocation = function () {
        ubicacionInput.value = "";
        if (ubicacionResumen) {
            ubicacionResumen.classList.remove("is-selected");
            ubicacionResumen.innerHTML = '<i class="bi bi-geo-alt"></i><span>Selecciona una ubicación.</span>';
        }
        fallback.value = "";
        setStatus("", false);
    };
    const renderFallback = function () {
        // En OSFRA la lista completa es el respaldo accesible del mapa. Para
        // GDS se conserva el comportamiento histórico: solo zonas sin mapa.
        const alternatives = warehouseCompany === "OSFRA"
            ? locations
            : locations.filter(function (location) { return !location.tiene_mapa; });
        const prompt = warehouseCompany === "OSFRA"
            ? "Ubicación alternativa por lista"
            : "Ubicación alternativa fuera del mapa";
        fallback.innerHTML = `<option value="">${prompt}</option>` + alternatives.map(function (location) {
            return `<option value="${escapeHtml(location.id)}">${escapeHtml(location.etiqueta)}</option>`;
        }).join("");
        fallback.disabled = !alternatives.length;
    };
    const loadLocations = function (preserveInitial) {
        const warehouseId = almacenSelect.value;
        locations = [];
        fallback.innerHTML = '<option value="">Cargando ubicaciones…</option>';
        fallback.disabled = true;
        mapButton.disabled = true;
        selectorPanel.hidden = true;
        if (!preserveInitial) clearLocation();
        if (!warehouseId) {
            setStatus("Selecciona primero un almacén.", false);
            return;
        }
        setStatus("Cargando ubicaciones…", false);
        const url = selector.dataset.urlTemplate.replace("/0/", `/${warehouseId}/`);
        fetch(url, {credentials: "same-origin", headers: {"X-Requested-With": "XMLHttpRequest"}})
            .then(function (response) {
                if (!response.ok) throw new Error("No se pudieron cargar las ubicaciones.");
                return response.json();
            })
            .then(function (data) {
                warehouseCompany = data.almacen.empresa || "";
                locations = (data.ubicaciones || []).filter(function (location) {
                    return String(location.id) !== excludedLocation;
                });
                const mapped = locations.filter(function (location) { return location.tiene_mapa; });
                mapButton.disabled = !mapped.length;
                if (mapped.length) {
                    mapButton.dataset.mapa = mapped[0].mapa;
                    mapButton.dataset.zona = "";
                    mapButton.dataset.almacen = data.almacen.etiqueta;
                }
                renderFallback();
                setStatus(locations.length ? "Elige el destino en el mapa o en la lista alternativa." : "No hay ubicaciones operativas disponibles.", !locations.length);
                if (preserveInitial && initialLocation) {
                    const current = locations.find(function (location) { return String(location.id) === String(initialLocation); });
                    if (current) selectLocation(current);
                }
            })
            .catch(function () {
                fallback.innerHTML = '<option value="">No se pudieron cargar las ubicaciones</option>';
                setStatus("No se pudieron cargar las ubicaciones del almacén.", true);
            });
    };

    almacenSelect.addEventListener("change", function () { loadLocations(false); });
    selector.addEventListener("almacen:seleccionar-ubicacion", function (event) {
        const detail = event.detail || {};
        initialLocation = String(detail.ubicacionId || "");
        almacenSelect.value = String(detail.almacenId || "");
        loadLocations(true);
    });
    fallback.addEventListener("change", function () {
        const location = locations.find(function (item) { return String(item.id) === fallback.value; });
        if (location) selectLocation(location); else clearLocation();
    });
    modal.querySelectorAll(".mapa-zona").forEach(function (zone) {
        zone.addEventListener("click", function () {
            const mapCanvas = zone.closest("[data-mapa-lienzo]");
            if (!mapCanvas || mapCanvas.hidden) return;
            const zoneKey = zone.dataset.zona;
            zoneLocations = locations.filter(function (location) {
                return location.mapa === mapCanvas.dataset.mapaLienzo && location.zona === zoneKey;
            }).sort(function (a, b) {
                const ordenCara = {FRENTE: 1, TRASERO: 2, LATERAL: 3, "": 0};
                return (ordenCara[a.cara || ""] - ordenCara[b.cara || ""]) || (a.espacio || 0) - (b.espacio || 0) || (a.nivel || 0) - (b.nivel || 0) || a.nombre.localeCompare(b.nombre, "es");
            });
            modal.querySelectorAll(".mapa-zona").forEach(function (item) { item.classList.toggle("is-active", item === zone); });
            zoneLabel.textContent = zoneLocations[0]?.rack || zone.textContent.trim() || zoneKey;
            selectorPanel.hidden = false;
            spacesBox.classList.toggle("is-zigzag", mapCanvas.dataset.mapaLienzo === "PRINCIPAL" && zoneKey === "RACK-R");
            const caras = [...new Set(zoneLocations.map(function (item) { return item.cara || ""; }))];
            if (caras.length > 1 || (caras.length === 1 && caras[0])) {
                spacesBox.innerHTML = '<div class="mapa-rack-caras" role="group" aria-label="Cara física">' + caras.map(function (cara) {
                    const etiqueta = zoneLocations.find(function (item) { return (item.cara || "") === cara; })?.cara_etiqueta || "Sin orientación";
                    return `<button type="button" class="btn btn-outline-primary" data-location-face="${escapeHtml(cara)}">${escapeHtml(etiqueta)}</button>`;
                }).join("") + '</div><p class="text-muted mb-0">Selecciona primero la cara física del rack.</p>';
                return;
            }
            spacesBox.innerHTML = renderSpaces(zoneLocations);
        });
    });
    const renderSpaces = function (items) {
        return items.length ? items.map(function (location) {
                const partes = [];
                if (location.cara_etiqueta) partes.push(location.cara_etiqueta);
                if (location.espacio) partes.push(`Espacio ${location.espacio}`);
                if (location.nivel) partes.push(`Nivel ${location.nivel}`);
                return `<button type="button" class="mapa-rack-espacio" data-location-id="${location.id}">${escapeHtml(partes.join(" · ") || location.nombre)}</button>`;
            }).join("") : '<span class="text-muted">No hay espacios activos registrados en esta zona.</span>';
    };
    spacesBox.addEventListener("click", function (event) {
        const faceButton = event.target.closest("[data-location-face]");
        if (faceButton) {
            const cara = faceButton.dataset.locationFace;
            spacesBox.innerHTML = `<button type="button" class="btn btn-sm btn-link p-0 mb-2" data-back-faces="true"><i class="bi bi-arrow-left"></i> Cambiar cara</button><div class="mapa-rack-espacios-lista">${renderSpaces(zoneLocations.filter(function (item) { return (item.cara || "") === cara; }))}</div>`;
            return;
        }
        if (event.target.closest("[data-back-faces]")) {
            const caras = [...new Set(zoneLocations.map(function (item) { return item.cara || ""; }))];
            spacesBox.innerHTML = '<div class="mapa-rack-caras" role="group" aria-label="Cara física">' + caras.map(function (cara) {
                const etiqueta = zoneLocations.find(function (item) { return (item.cara || "") === cara; })?.cara_etiqueta || "Sin orientación";
                return `<button type="button" class="btn btn-outline-primary" data-location-face="${escapeHtml(cara)}">${escapeHtml(etiqueta)}</button>`;
            }).join("") + '</div>';
            return;
        }
        const button = event.target.closest("[data-location-id]");
        if (!button) return;
        const location = locations.find(function (item) { return String(item.id) === button.dataset.locationId; });
        if (!location || !selectLocation(location)) return;
        modal.classList.remove("is-open");
        modal.setAttribute("aria-hidden", "true");
        document.body.classList.remove("mapa-rack-bloqueado");
        mapButton.focus();
    });

    if (almacenSelect.value) loadLocations(true);
});
