(function () {
    const modal = document.getElementById("modalClaveSAT");

    if (!modal) {
        return;
    }

    const searchUrl = modal.dataset.satSearchUrl;
    const inputBusqueda = document.getElementById("busquedaClaveSAT");
    const contenedorResultados = document.getElementById("claveSATResultados");
    const loading = document.getElementById("claveSATLoading");
    const empty = document.getElementById("claveSATEmpty");

    let targetInputId = null;
    let timeoutBusqueda = null;

    function limpiarTexto(texto) {
        return String(texto || "")
            .replace(/\s+/g, " ")
            .trim()
            .slice(0, 90);
    }

    function setLoading(activo) {
        if (!loading) {
            return;
        }

        loading.classList.toggle("d-none", !activo);
    }

    function setEmpty(activo) {
        if (!empty) {
            return;
        }

        empty.classList.toggle("d-none", !activo);
    }

    function limpiarResultados() {
        if (contenedorResultados) {
            contenedorResultados.innerHTML = "";
        }

        setEmpty(false);
    }

    function crearResultadoItem(item) {
        const row = document.createElement("button");
        row.type = "button";
        row.className = "cotizador-sat-result-item";
        row.dataset.claveSat = item.clave;

        const main = document.createElement("div");
        main.className = "cotizador-sat-result-main";

        const clave = document.createElement("strong");
        clave.textContent = item.clave;

        const descripcion = document.createElement("span");
        descripcion.textContent = item.descripcion;

        main.appendChild(clave);
        main.appendChild(descripcion);

        const action = document.createElement("div");
        action.className = "cotizador-sat-result-action";
        action.innerHTML = '<i class="bi bi-check2-circle"></i> Usar';

        row.appendChild(main);
        row.appendChild(action);

        row.addEventListener("click", function () {
            seleccionarClaveSAT(item.clave);
        });

        return row;
    }

    function renderResultados(resultados) {
        limpiarResultados();

        if (!resultados || resultados.length === 0) {
            setEmpty(true);
            return;
        }

        resultados.forEach(function (item) {
            contenedorResultados.appendChild(crearResultadoItem(item));
        });
    }

    async function buscarClavesSAT(query) {
        query = limpiarTexto(query);

        if (query.length < 2) {
            limpiarResultados();
            return;
        }

        setLoading(true);
        setEmpty(false);

        try {
            const url = `${searchUrl}?q=${encodeURIComponent(query)}`;
            const response = await fetch(url, {
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                },
            });

            if (!response.ok) {
                throw new Error("Error al buscar claves SAT.");
            }

            const data = await response.json();
            renderResultados(data.results || []);
        } catch (error) {
            limpiarResultados();
            setEmpty(true);
            console.error(error);
        } finally {
            setLoading(false);
        }
    }

    function seleccionarClaveSAT(clave) {
        if (!targetInputId) {
            return;
        }

        const inputDestino = document.getElementById(targetInputId);

        if (!inputDestino) {
            return;
        }

        inputDestino.value = clave;
        inputDestino.dispatchEvent(new Event("input", { bubbles: true }));
        inputDestino.dispatchEvent(new Event("change", { bubbles: true }));

        if (typeof bootstrap !== "undefined") {
            const instancia = bootstrap.Modal.getInstance(modal);

            if (instancia) {
                instancia.hide();
            }
        }

        inputDestino.focus();
    }

    modal.addEventListener("show.bs.modal", function (event) {
        const boton = event.relatedTarget;

        if (!boton) {
            return;
        }

        targetInputId = boton.dataset.satTargetInput || null;

        const textoSugerido = limpiarTexto(boton.dataset.satSearchText || "");
        const inputDestino = targetInputId ? document.getElementById(targetInputId) : null;
        const claveActual = inputDestino ? limpiarTexto(inputDestino.value) : "";

        inputBusqueda.value = textoSugerido || claveActual;
        limpiarResultados();

        if (inputBusqueda.value.length >= 2) {
            buscarClavesSAT(inputBusqueda.value);
        }
    });

    modal.addEventListener("shown.bs.modal", function () {
        if (inputBusqueda) {
            inputBusqueda.focus();
            inputBusqueda.select();
        }
    });

    inputBusqueda.addEventListener("input", function () {
        clearTimeout(timeoutBusqueda);

        timeoutBusqueda = setTimeout(function () {
            buscarClavesSAT(inputBusqueda.value);
        }, 280);
    });
})();