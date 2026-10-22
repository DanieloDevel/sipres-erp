(function () {
    "use strict";

    function iniciarBuscador() {
        const buscador = document.getElementById("sistemaUsuariosSearch");

        if (!buscador || buscador.dataset.searchInitialized === "true") {
            return;
        }

        const tabla = buscador
            .closest(".ui-card")
            ?.querySelector(".ui-table tbody");

        if (!tabla) return;

        const filas = Array.from(
            tabla.querySelectorAll("tr[data-search]")
        );

        function normalizar(texto) {
            return String(texto || "")
                .normalize("NFD")
                .replace(/[\u0300-\u036f]/g, "")
                .toLowerCase()
                .trim();
        }

        function filtrar() {
            const consulta = normalizar(buscador.value);

            filas.forEach((fila) => {
                const contenido = normalizar(fila.dataset.search);
                fila.hidden = !contenido.includes(consulta);
            });
        }

        buscador.addEventListener("input", filtrar);
        buscador.dataset.searchInitialized = "true";
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", iniciarBuscador);
    } else {
        iniciarBuscador();
    }
})();
document.addEventListener("DOMContentLoaded", () => {
    const tipo = document.getElementById("id_tipo_persona");
    if (!tipo) return;
    const selectoresTrabajador = Array.from(document.querySelectorAll('select[name="trabajador"]'));
    const selectorTrabajadorPrincipal = document.querySelector(
        '[data-persona-section="TRABAJADOR"] select[name="trabajador"]'
    );
    const empresa = document.getElementById("id_empresa");
    const area = document.getElementById("id_area");
    selectoresTrabajador.forEach((selector) => {
        if (selector !== selectorTrabajadorPrincipal) {
            selector.disabled = true;
            selector.removeAttribute("id");
        }
    });
    function filtrarPorAdscripcion(selector) {
        if (!selector) return;
        const empresaId = empresa?.value || "";
        const areaId = area?.value || "";
        Array.from(selector.options).forEach((option) => {
            if (!option.value) return;
            const coincideEmpresa = !empresaId || option.dataset.empresaId === empresaId;
            const coincideArea = !areaId || option.dataset.areaId === areaId;
            option.hidden = !(coincideEmpresa && coincideArea);
        });
        const seleccionada = selector.options[selector.selectedIndex];
        if (seleccionada?.hidden) selector.value = "";
    }
    const actualizar = () => {
        document.querySelectorAll("[data-persona-section]").forEach((section) => {
            const visible = section.dataset.personaSection === tipo.value;
            section.classList.toggle("d-none", !visible);
            section.querySelectorAll("select,input").forEach((control) => {
                control.disabled = !visible;
                if (!visible) control.value = "";
            });
        });
        filtrarPorAdscripcion(selectorTrabajadorPrincipal);
        filtrarPorAdscripcion(document.querySelector(
            '[data-persona-section="PERSONAL_EXTERNO"] select[name="personal_externo"]'
        ));
    };
    tipo.addEventListener("change", actualizar);
    empresa?.addEventListener("change", actualizar);
    area?.addEventListener("change", actualizar);
    actualizar();
});
