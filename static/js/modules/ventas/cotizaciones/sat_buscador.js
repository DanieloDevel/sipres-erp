(function () {
    const modal = document.getElementById("modalClaveSAT");

    if (!modal) {
        return;
    }

    const searchUrl = modal.dataset.satSearchUrl;
    const inputBusqueda = document.getElementById("busquedaClaveSAT");
    const btnBuscar = document.getElementById("btnBuscarClaveSAT");
    const contenedorResultados = document.getElementById("claveSATResultados");
    const loading = document.getElementById("claveSATLoading");
    const empty = document.getElementById("claveSATEmpty");

    let targetInputId = null;
    let targetSaveUrl = null;
    let tipoPartidaActual = "";
    let descripcionPartidaActual = "";
    let categoriaPartidaActual = "";

    function getCookie(name) {
        if (window.SIPRES_COTIZADOR_CSRF) {
            return window.SIPRES_COTIZADOR_CSRF;
        }
        const value = `; ${document.cookie}`;
        const parts = value.split(`; ${name}=`);

        if (parts.length === 2) {
            return parts.pop().split(";").shift();
        }

        return "";
    }

    function limpiarTexto(texto) {
        return String(texto || "")
            .replace(/\s+/g, " ")
            .trim()
            .slice(0, 140);
    }

    function limpiarContexto(texto, limite) {
        return String(texto || "")
            .replace(/\s+/g, " ")
            .trim()
            .slice(0, limite);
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

    function setBotonBuscando(activo) {
        if (!btnBuscar) {
            return;
        }

        btnBuscar.disabled = activo;

        if (activo) {
            btnBuscar.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Buscando...';
        } else {
            btnBuscar.innerHTML = '<i class="bi bi-search"></i> Buscar';
        }
    }

    function crearFuenteItem(fuente) {
        const item = document.createElement("small");
        item.className = "cotizador-sat-source";
        item.textContent = fuente;
        return item;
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
        descripcion.textContent =
            item.descripcion || "Sin descripción";

        main.appendChild(clave);
        main.appendChild(descripcion);

        if (item.motivo) {
            const motivo = document.createElement("small");
            motivo.className = "text-muted";
            motivo.textContent = item.motivo;

            main.appendChild(motivo);
        }

        const actionWrap = document.createElement("div");
        actionWrap.className = "cotizador-sat-result-side";

        const action = document.createElement("div");
        action.className = "cotizador-sat-result-action";
        action.innerHTML =
            '<i class="bi bi-check2-circle"></i> Usar y guardar';

        actionWrap.appendChild(action);

        row.appendChild(main);
        row.appendChild(actionWrap);

        row.addEventListener("click", function () {
            seleccionarClaveSAT(item);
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

    async function buscarClavesSAT() {
        const query = limpiarTexto(inputBusqueda.value);

        if (query.length < 3) {
            limpiarResultados();
            setEmpty(true);
            return;
        }

        setLoading(true);
        setEmpty(false);
        setBotonBuscando(true);

        try {
            const parametros = new URLSearchParams({ q: query });
            if (descripcionPartidaActual) {
                parametros.set("descripcion", descripcionPartidaActual);
            }
            if (categoriaPartidaActual) {
                parametros.set("categoria", categoriaPartidaActual);
            }
            const url = `${searchUrl}?${parametros.toString()}`;
            const response = await fetch(url, {
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                },
            });

            const data = await response.json();

            if (!response.ok || !data.ok) {
                throw new Error(data.error || "Error al buscar claves SAT.");
            }

            renderResultados(data.results || []);
        } catch (error) {
            limpiarResultados();
            setEmpty(true);
            console.error(error);
        } finally {
            setLoading(false);
            setBotonBuscando(false);
        }
    }

    async function guardarClaveSAT(item, saveUrl = targetSaveUrl) {
        if (!saveUrl) {
            throw new Error("No se encontró la URL para guardar la clave SAT.");
        }

        const formData = new FormData();
        formData.append("clave", item.clave);
        formData.append("descripcion", item.descripcion || "");

        if (item.termino_busqueda) {
            formData.append(
                "termino_busqueda",
                item.termino_busqueda
            );
        }

        const response = await fetch(saveUrl, {
            method: "POST",
            headers: {
                "X-CSRFToken": getCookie("csrftoken"),
                "X-Requested-With": "XMLHttpRequest",
            },
            body: formData,
        });

        const data = await response.json();

        if (!response.ok || !data.ok) {
            throw new Error(data.error || "No se pudo guardar la clave SAT.");
        }

        return data;
    }

    async function seleccionarClaveSAT(item) {
        if (!targetInputId) {
            return;
        }

        const inputDestino = document.getElementById(targetInputId);

        if (!inputDestino) {
            return;
        }

        inputDestino.value = item.clave;
        inputDestino.dispatchEvent(new Event("input", { bubbles: true }));
        inputDestino.dispatchEvent(new Event("change", { bubbles: true }));

        try {
            item.termino_busqueda = limpiarTexto(
                inputBusqueda ? inputBusqueda.value : ""
            );
            await guardarClaveSAT(item);

            if (typeof bootstrap !== "undefined") {
                const instancia = bootstrap.Modal.getInstance(modal);

                if (instancia) {
                    instancia.hide();
                }
            }

            inputDestino.focus();
        } catch (error) {
            console.error(error);
            window.SiPREsModal.informar({ titulo: "No se pudo guardar", mensaje: error.message || "No se pudo guardar la clave SAT.", variante: "danger" });
        }
    }

    modal.addEventListener("show.bs.modal", function (event) {
        const boton = event.relatedTarget;

        if (!boton) {
            return;
        }

        targetInputId = boton.dataset.satTargetInput || null;
        targetSaveUrl = boton.dataset.satSaveUrl || null;
        tipoPartidaActual = boton.dataset.satTipo || "";
        descripcionPartidaActual = limpiarContexto(
            boton.dataset.satSearchDescription || "",
            800
        );
        categoriaPartidaActual = limpiarContexto(
            boton.dataset.satSearchCategory || tipoPartidaActual,
            120
        );

        const textoSugerido = limpiarTexto(boton.dataset.satSearchText || "");
        const inputDestino = targetInputId ? document.getElementById(targetInputId) : null;
        const claveActual = inputDestino ? limpiarTexto(inputDestino.value) : "";

        inputBusqueda.value = textoSugerido || claveActual;
        limpiarResultados();
    });

    modal.addEventListener("shown.bs.modal", function () {
        if (inputBusqueda) {
            inputBusqueda.focus();
            inputBusqueda.select();
        }
    });

    if (btnBuscar) {
        btnBuscar.addEventListener("click", buscarClavesSAT);
    }

    if (inputBusqueda) {
        inputBusqueda.addEventListener("keydown", function (event) {
            if (event.key === "Enter") {
                event.preventDefault();
                buscarClavesSAT();
            }
        });
    }

    document.addEventListener("keydown", async function (event) {
        if (event.key !== "Enter") {
            return;
        }

        const inputDestino = event.target;

        if (
            !(inputDestino instanceof HTMLInputElement) ||
            !inputDestino.id.startsWith("claveSatDetalle")
        ) {
            return;
        }

        event.preventDefault();

        const clave = String(inputDestino.value || "").replace(/\D/g, "");

        if (!/^\d{8}$/.test(clave)) {
            window.SiPREsModal.informar({ titulo: "Clave SAT inválida", mensaje: "La clave SAT debe contener exactamente 8 dígitos.", variante: "warning" });
            inputDestino.focus();
            return;
        }

        const botonesSAT = document.querySelectorAll(
            "[data-sat-target-input][data-sat-save-url]"
        );

        const botonRelacionado = Array.from(botonesSAT).find(function (boton) {
            return boton.dataset.satTargetInput === inputDestino.id;
        });

        if (!botonRelacionado) {
            window.SiPREsModal.informar({ titulo: "Configuración no disponible", mensaje: "No se encontró la configuración para guardar esta clave SAT.", variante: "danger" });
            return;
        }

        const saveUrl = botonRelacionado.dataset.satSaveUrl;

        inputDestino.disabled = true;

        try {
            await guardarClaveSAT(
                {
                    clave: clave,
                    descripcion: "",
                },
                saveUrl
            );

            inputDestino.value = clave;
            inputDestino.classList.remove("is-invalid");
            inputDestino.classList.add("is-valid");

            inputDestino.dispatchEvent(
                new Event("input", { bubbles: true })
            );

            inputDestino.dispatchEvent(
                new Event("change", { bubbles: true })
            );

            window.setTimeout(function () {
                inputDestino.classList.remove("is-valid");
            }, 1800);
        } catch (error) {
            console.error(error);
            inputDestino.classList.add("is-invalid");
            window.SiPREsModal.informar({ titulo: "No se pudo guardar", mensaje: error.message || "No se pudo guardar la clave SAT.", variante: "danger" });
        } finally {
            inputDestino.disabled = false;
            inputDestino.focus();
        }
    });
})();
