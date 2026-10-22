document.addEventListener("DOMContentLoaded", function () {
    const alcance = document.getElementById("id_alcance");
    const empresa = document.getElementById("id_empresa");
    const bloque = document.getElementById("diaNoLaborableTrabajadores");
    const buscar = document.getElementById("diaNoLaborableBuscarTrabajador");
    const resultados = document.getElementById("diaNoLaborableResultados");
    const seleccionados = document.getElementById("diaNoLaborableSeleccionados");
    if (!alcance || !bloque || !buscar || !resultados || !seleccionados) return;

    let temporizador = null;
    const actualizarAlcance = () => {
        bloque.hidden = alcance.value !== "TRABAJADORES";
    };
    const quitar = (id) => {
        seleccionados.querySelector(`[data-worker-id="${id}"]`)?.remove();
        seleccionados.querySelector(`input[name="trabajadores"][value="${id}"]`)?.remove();
    };
    const enlazar = (chip) => chip.querySelector("button")?.addEventListener("click", () => quitar(chip.dataset.workerId));
    const agregar = (trabajador) => {
        if (seleccionados.querySelector(`input[name="trabajadores"][value="${trabajador.id}"]`)) return;
        const chip = document.createElement("span");
        chip.className = "dia-no-laborable-chip";
        chip.dataset.workerId = trabajador.id;
        chip.innerHTML = '<span></span><button type="button" aria-label="Quitar trabajador"><i class="bi bi-x"></i></button>';
        chip.querySelector("span").textContent = trabajador.nombre;
        const input = document.createElement("input");
        input.type = "hidden";
        input.name = "trabajadores";
        input.value = trabajador.id;
        seleccionados.append(chip, input);
        enlazar(chip);
    };

    seleccionados.querySelectorAll(".dia-no-laborable-chip").forEach(enlazar);
    alcance.addEventListener("change", actualizarAlcance);
    buscar.addEventListener("input", function () {
        window.clearTimeout(temporizador);
        const termino = buscar.value.trim();
        if (termino.length < 2) {
            resultados.hidden = true;
            return;
        }
        temporizador = window.setTimeout(function () {
            const params = new URLSearchParams({q: termino});
            if (empresa?.value) params.set("empresa", empresa.value);
            fetch(`${bloque.dataset.searchUrl}?${params}`, {headers: {"X-Requested-With": "XMLHttpRequest"}})
                .then((response) => response.json())
                .then((data) => {
                    resultados.innerHTML = "";
                    data.resultados.forEach((trabajador) => {
                        const boton = document.createElement("button");
                        boton.type = "button";
                        boton.innerHTML = "<strong></strong><small></small>";
                        boton.querySelector("strong").textContent = trabajador.nombre;
                        boton.querySelector("small").textContent = `${trabajador.area} · ${trabajador.puesto}`;
                        boton.addEventListener("click", () => {
                            agregar(trabajador);
                            buscar.value = "";
                            resultados.hidden = true;
                        });
                        resultados.appendChild(boton);
                    });
                    if (!data.resultados.length) resultados.textContent = "Sin coincidencias.";
                    resultados.hidden = false;
                });
        }, 250);
    });
    actualizarAlcance();
});
