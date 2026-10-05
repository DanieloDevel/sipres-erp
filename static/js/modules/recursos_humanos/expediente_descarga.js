document.addEventListener("DOMContentLoaded", () => {
    const forms = document.querySelectorAll("#descargaDocumentosForm, [data-expediente-descarga]");
    forms.forEach((form) => inicializarDescarga(form));
});

function inicializarDescarga(form) {
    const selectorTodos = form.querySelector("[data-seleccionar-todos]");
    const documentos = Array.from(form.querySelectorAll('input[name="documentos"]'));
    const sincronizarTodos = () => {
        if (!selectorTodos) return;
        const seleccionados = documentos.filter((campo) => campo.checked).length;
        selectorTodos.checked = documentos.length > 0 && seleccionados === documentos.length;
        selectorTodos.indeterminate = seleccionados > 0 && seleccionados < documentos.length;
    };
    selectorTodos?.addEventListener("change", () => {
        documentos.forEach((campo) => { campo.checked = selectorTodos.checked; });
        sincronizarTodos();
    });
    documentos.forEach((campo) => campo.addEventListener("change", sincronizarTodos));
    sincronizarTodos();
    if (form.id !== "descargaDocumentosForm") return;
    let descargando = false;
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (descargando) return;
        const error = document.getElementById("descargaDocumentosError");
        const estado = document.getElementById("descargaDocumentosEstado");
        error.classList.add("d-none");
        estado.textContent = "";
        const data = new FormData(form);
        data.set("alcance", event.submitter?.value || "seleccionados");
        if (data.get("alcance") !== "todos" && !data.getAll("documentos").length) {
            error.textContent = "Selecciona al menos un documento.";
            error.classList.remove("d-none");
            return;
        }
        descargando = true;
        const botones = form.querySelectorAll('button[type="submit"]');
        botones.forEach(boton => boton.disabled = true);
        estado.textContent = "Preparando descarga…";
        try {
            const response = await fetch(form.action, {
                method: "POST", body: data,
                headers: {"X-Requested-With": "XMLHttpRequest"}
            });
            if (!response.ok || !response.headers.get("Content-Type")?.includes("application/zip")) {
                let mensaje = "No se pudo descargar. Verifica tu sesión o vuelve a abrir el expediente.";
                if (response.headers.get("Content-Type")?.includes("application/json")) {
                    mensaje = (await response.json()).error || mensaje;
                }
                throw new Error(mensaje);
            }
            const url = URL.createObjectURL(await response.blob());
            const enlace = document.createElement("a");
            enlace.href = url;
            enlace.download = "expediente_documentos.zip";
            document.body.appendChild(enlace);
            enlace.click();
            enlace.remove();
            setTimeout(() => URL.revokeObjectURL(url), 60000);
            estado.textContent = "Descarga preparada.";
        } catch (e) {
            estado.textContent = "";
            error.textContent = e.message;
            error.classList.remove("d-none");
        } finally {
            descargando = false;
            botones.forEach(boton => boton.disabled = false);
        }
    });
}
