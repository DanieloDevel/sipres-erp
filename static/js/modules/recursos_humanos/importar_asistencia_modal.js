(() => {
    'use strict';
    const modal = document.getElementById('modalImportarAsistencia');
    if (!modal) return;
    const form = modal.querySelector('form');
    const input = modal.querySelector('input[type=file]');
    const zona = modal.querySelector('[data-asistencia-dropzone]');
    const estado = modal.querySelector('#estadoArchivoAsistencia');
    const quitar = modal.querySelector('[data-asistencia-quitar]');
    const boton = form.querySelector('button[type=submit]');
    const limite = 15 * 1024 * 1024;
    function mostrar(texto, error) {
        estado.textContent = texto;
        estado.classList.toggle('text-danger', error);
        zona.classList.toggle('is-invalid-file', error);
        zona.classList.toggle('is-selected', !error && input.files.length === 1);
    }
    function revisar() {
        const archivo = input.files[0];
        let error = '';
        if (input.files.length > 1) error = 'Selecciona únicamente un archivo.';
        else if (archivo && !/\.xlsx$/i.test(archivo.name)) error = 'Selecciona un archivo .xlsx.';
        else if (archivo && (archivo.size === 0 || archivo.size > limite)) error = 'El Excel debe contener datos y no superar 15 MB.';
        input.setCustomValidity(error);
        quitar.hidden = !archivo;
        boton.disabled = !archivo || !!error;
        mostrar(error || (archivo ? archivo.name : ''), !!error);
    }
    // El label y el input conservan su activación nativa; evitar doble selector.
    zona.addEventListener('click', e => {
        if (e.target.closest('input, label, button, a')) return;
        input.click();
    });
    input.addEventListener('change', revisar);
    quitar.addEventListener('click', () => { input.value = ''; revisar(); input.focus(); });
    for (const tipo of ['dragenter', 'dragover']) zona.addEventListener(tipo, e => {
        e.preventDefault(); zona.classList.add('is-dragging');
        if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
    });
    zona.addEventListener('dragleave', e => {
        if (!zona.contains(e.relatedTarget)) zona.classList.remove('is-dragging');
    });
    // Evitar que un archivo soltado fuera de la zona navegue fuera de la vista.
    modal.addEventListener('dragover', e => e.preventDefault());
    modal.addEventListener('drop', e => e.preventDefault());
    zona.addEventListener('drop', e => {
        e.preventDefault(); zona.classList.remove('is-dragging');
        const archivos = e.dataTransfer && e.dataTransfer.files;
        if (!archivos || archivos.length !== 1) {
            input.value = ''; revisar(); mostrar('Suelta únicamente un archivo Excel.', true); return;
        }
        try { input.files = archivos; }
        catch (_) { input.value = ''; revisar(); mostrar('Usa el selector para elegir el archivo.', true); return; }
        revisar();
    });
    modal.addEventListener('hidden.bs.modal', () => {
        if (form.dataset.sipresSubmitting !== 'true') { form.reset(); revisar(); }
    });
    window.addEventListener('pageshow', () => revisar());
    revisar();
    if (modal.dataset.reabrir === 'true' && window.bootstrap) {
        window.bootstrap.Modal.getOrCreateInstance(modal).show();
    }
})();
