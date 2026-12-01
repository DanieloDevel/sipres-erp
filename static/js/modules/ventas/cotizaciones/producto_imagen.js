document.addEventListener("DOMContentLoaded", function () {
    const modalEl = document.getElementById("modalProductoImagenEditor");

    if (!modalEl) {
        return;
    }

    const modalEditor = bootstrap.Modal.getOrCreateInstance(modalEl);

    const nombreProducto = document.getElementById(
        "productoImagenEditorNombre"
    );

    const input = document.getElementById(
        "productoImagenInput"
    );

    const dropzone = document.getElementById(
        "productoImagenDropzone"
    );

    const stage = document.getElementById(
        "productoImagenEditorStage"
    );

    const canvas = document.getElementById(
        "productoImagenCanvas"
    );

    const ctx = canvas.getContext("2d");

    const zoomInput = document.getElementById(
        "productoImagenZoom"
    );

    const zoomValor = document.getElementById(
        "productoImagenZoomValor"
    );

    const rotacionInput = document.getElementById(
        "productoImagenRotacion"
    );

    const rotacionValor = document.getElementById(
        "productoImagenRotacionValor"
    );

    const btnRestablecer = document.getElementById(
        "btnProductoImagenRestablecer"
    );

    const btnSeleccionar = document.getElementById(
        "btnProductoImagenSeleccionar"
    );

    const btnCambiar = document.getElementById(
        "btnProductoImagenCambiar"
    );

    const btnGuardar = document.getElementById(
        "btnProductoImagenGuardar"
    );

    const status = document.getElementById(
        "productoImagenEditorStatus"
    );


    let saveUrl = "";
    let deleteUrl = "";

    let image = null;

    let baseScale = 1;
    let zoom = 1;
    let rotacion = 0;

    // Posición del centro de la imagen respecto del centro del lienzo.
    let offsetX = 0;
    let offsetY = 0;

    let dragging = false;
    let dragStartX = 0;
    let dragStartY = 0;
    let offsetStartX = 0;
    let offsetStartY = 0;


    function getCookie(name) {
        if (window.SIPRES_COTIZADOR_CSRF) {
            return window.SIPRES_COTIZADOR_CSRF;
        }
        let cookieValue = null;

        if (document.cookie && document.cookie !== "") {
            const cookies = document.cookie.split(";");

            for (let cookie of cookies) {
                cookie = cookie.trim();

                if (cookie.startsWith(name + "=")) {
                    cookieValue = decodeURIComponent(
                        cookie.substring(name.length + 1)
                    );

                    break;
                }
            }
        }

        return cookieValue;
    }

    async function readJsonResponse(response) {
        if (response.redirected || response.status === 401) {
            throw new Error(
                "Tu sesión expiró. Inicia sesión nuevamente y vuelve a intentarlo."
            );
        }

        const contentType = response.headers.get("content-type") || "";
        if (!contentType.includes("application/json")) {
            if (response.status === 403) {
                throw new Error(
                    "La solicitud fue rechazada por la protección CSRF. " +
                    "Recarga la página antes de volver a intentarlo."
                );
            }
            throw new Error(
                `El servidor devolvió una respuesta inesperada (HTTP ${response.status}).`
            );
        }

        let data;
        try {
            data = await response.json();
        } catch (jsonError) {
            throw new Error("El servidor devolvió un JSON inválido.");
        }

        if (!response.ok || !data.ok) {
            throw new Error(
                data.error || `No se pudo completar la operación (HTTP ${response.status}).`
            );
        }
        return data;
    }


    function setStatus(message, type = "") {
        status.textContent = message || "";

        status.classList.remove(
            "text-danger",
            "text-success",
            "text-muted"
        );

        if (type === "error") {
            status.classList.add("text-danger");
        } else if (type === "success") {
            status.classList.add("text-success");
        } else {
            status.classList.add("text-muted");
        }
    }


    function actualizarEtiquetas() {
        zoomValor.textContent = `${Math.round(zoom * 100)} %`;
        rotacionValor.textContent = `${rotacion}°`;
    }


    function configurarZoomMinimo() {
        if (!image) return;

        // La diagonal es el peor caso de dimensiones para CUALQUIER ángulo.
        // De este modo el usuario siempre podrá alejar hasta mostrar la
        // imagen completa, incluso si se rota 45° o es muy alargada.
        const diagonal = Math.hypot(image.naturalWidth, image.naturalHeight);
        const zoomParaEncajar = Math.min(
            canvas.width,
            canvas.height
        ) / (baseScale * diagonal);

        // 90 % de la escala de encaje deja un pequeño margen blanco.
        const minimo = Math.min(1, zoomParaEncajar * 0.9);
        zoomInput.min = String(minimo);
        zoomInput.max = "3";
        zoomInput.step = "any";
    }


    function resetEditor() {
        input.value = "";
        image = null;
        baseScale = 1;
        zoom = 1;
        rotacion = 0;
        offsetX = 0;
        offsetY = 0;
        dragging = false;
        zoomInput.min = "0.1";
        zoomInput.value = "1";
        rotacionInput.value = "0";
        actualizarEtiquetas();
        canvas.classList.remove("is-dragging");
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        dropzone.style.display = "";
        stage.classList.remove("is-active");
        setStatus("");
    }


    function constrainOffsets() {
        if (!image) return;

        const scale = baseScale * zoom;
        const angle = rotacion * Math.PI / 180;
        const width = image.naturalWidth * scale;
        const height = image.naturalHeight * scale;
        const cos = Math.abs(Math.cos(angle));
        const sin = Math.abs(Math.sin(angle));
        const rotatedWidth = width * cos + height * sin;
        const rotatedHeight = width * sin + height * cos;

        // Si la imagen cabe, mantenerla centrada. Si es mayor, permitir
        // desplazarla hasta el borde sin perderla fuera del lienzo.
        const maxX = Math.max(0, (rotatedWidth - canvas.width) / 2);
        const maxY = Math.max(0, (rotatedHeight - canvas.height) / 2);
        offsetX = Math.max(-maxX, Math.min(maxX, offsetX));
        offsetY = Math.max(-maxY, Math.min(maxY, offsetY));
    }


    function draw() {
        if (!image) return;
        constrainOffsets();

        // El canvas que se ve es exactamente el que se exporta como PNG.
        // Blanco opaco en zonas descubiertas al alejar o girar.
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);

        ctx.save();
        ctx.translate(canvas.width / 2 + offsetX, canvas.height / 2 + offsetY);
        ctx.rotate(rotacion * Math.PI / 180);
        ctx.scale(baseScale * zoom, baseScale * zoom);
        ctx.drawImage(
            image,
            -image.naturalWidth / 2,
            -image.naturalHeight / 2
        );
        ctx.restore();
    }


    function restablecerEncuadre() {
        if (!image) return;
        zoom = 1;
        rotacion = 0;
        offsetX = 0;
        offsetY = 0;
        zoomInput.value = "1";
        rotacionInput.value = "0";
        actualizarEtiquetas();
        draw();
    }


    function initializeImage(img) {
        image = img;

        // Mantener el encuadre inicial anterior: cubrir el cuadrado al 100 %.
        // El nuevo mínimo del slider permite después alejar hasta encajar.
        baseScale = Math.max(
            canvas.width / image.naturalWidth,
            canvas.height / image.naturalHeight
        );
        configurarZoomMinimo();
        restablecerEncuadre();

        dropzone.style.display = "none";
        stage.classList.add("is-active");
    }


    function loadFile(file) {
        if (!file) {
            return;
        }

        if (!file.type.startsWith("image/")) {
            setStatus(
                "Selecciona un archivo de imagen válido.",
                "error"
            );

            return;
        }

        if (file.size > 12 * 1024 * 1024) {
            setStatus(
                "La imagen no puede superar los 12 MB.",
                "error"
            );

            return;
        }

        const reader = new FileReader();

        reader.onload = function (event) {
            const img = new Image();

            img.onload = function () {
                initializeImage(img);
            };

            img.onerror = function () {
                setStatus(
                    "No se pudo leer la imagen seleccionada.",
                    "error"
                );
            };

            img.src = event.target.result;
        };

        reader.readAsDataURL(file);
    }


    function loadExistingImage(url) {
        if (!url) {
            return;
        }

        const img = new Image();

        img.onload = function () {
            initializeImage(img);
        };

        img.onerror = function () {
            resetEditor();

            setStatus(
                "No se pudo cargar la imagen actual. " +
                "Puedes seleccionar una nueva.",
                "error"
            );
        };

        img.src = url;
    }


    function openEditor(button) {
        const productName = (
            button.dataset.productName || "Producto"
        );

        saveUrl = button.dataset.saveUrl || "";
        deleteUrl = button.dataset.deleteUrl || "";

        const currentImage = (
            button.dataset.currentImage || ""
        );
        const imageScope = button.dataset.imageScope || "partida";

        nombreProducto.textContent = productName;

        resetEditor();

        if (imageScope === "catalogo") {
            setStatus(
                "Esta imagen pertenece al producto del catálogo y se mostrará " +
                "en las demás cotizaciones que utilicen el mismo producto."
            );
        } else {
            setStatus("Esta imagen se guardará únicamente en esta partida.");
        }

        const parentModal = button.closest(".modal");

        const showEditor = function () {
            modalEditor.show();

            if (currentImage) {
                loadExistingImage(currentImage);
            }
        };

        if (
            parentModal
            && parentModal.id !== "modalProductoImagenEditor"
        ) {
            const parentInstance = bootstrap.Modal.getInstance(
                parentModal
            );

            parentModal.addEventListener(
                "hidden.bs.modal",
                showEditor,
                { once: true }
            );

            if (parentInstance) {
                parentInstance.hide();
            } else {
                showEditor();
            }

            return;
        }

        showEditor();
    }


    document.addEventListener(
        "click",
        function (event) {
            const button = event.target.closest(
                ".js-product-image-editor-open"
            );

            if (!button) {
                return;
            }

            event.preventDefault();

            openEditor(button);
        }
    );


    btnSeleccionar.addEventListener(
        "click",
        function (event) {
            event.stopPropagation();

            input.click();
        }
    );


    btnCambiar.addEventListener(
        "click",
        function () {
            input.click();
        }
    );


    dropzone.addEventListener(
        "click",
        function (event) {
            if (
                event.target.closest(
                    "#btnProductoImagenSeleccionar"
                )
            ) {
                return;
            }

            input.click();
        }
    );


    input.addEventListener(
        "change",
        function () {
            const file = input.files[0];

            if (file) {
                loadFile(file);
            }
        }
    );


    ["dragenter", "dragover"].forEach(function (eventName) {
        dropzone.addEventListener(
            eventName,
            function (event) {
                event.preventDefault();
                event.stopPropagation();

                dropzone.classList.add(
                    "is-dragging"
                );
            }
        );
    });


    ["dragleave", "drop"].forEach(function (eventName) {
        dropzone.addEventListener(
            eventName,
            function (event) {
                event.preventDefault();
                event.stopPropagation();

                dropzone.classList.remove(
                    "is-dragging"
                );
            }
        );
    });


    dropzone.addEventListener(
        "drop",
        function (event) {
            const file = (
                event.dataTransfer.files[0]
            );

            if (file) {
                loadFile(file);
            }
        }
    );


    zoomInput.addEventListener(
        "input",
        function () {
            if (!image) return;

            const nuevoZoom = Number(zoomInput.value);
            if (!Number.isFinite(nuevoZoom) || nuevoZoom <= 0) return;

            const anterior = zoom;
            zoom = nuevoZoom;

            // Conservar el mismo centro de encuadre al cambiar el zoom.
            const factor = zoom / anterior;
            offsetX *= factor;
            offsetY *= factor;

            actualizarEtiquetas();
            draw();
        }
    );


    rotacionInput.addEventListener(
        "input",
        function () {
            if (!image) return;
            rotacion = Number(rotacionInput.value);
            if (!Number.isFinite(rotacion)) rotacion = 0;
            actualizarEtiquetas();
            draw();
        }
    );


    btnRestablecer.addEventListener(
        "click",
        restablecerEncuadre
    );


    canvas.addEventListener(
        "pointerdown",
        function (event) {
            if (!image) {
                return;
            }

            dragging = true;

            canvas.classList.add(
                "is-dragging"
            );

            canvas.setPointerCapture(
                event.pointerId
            );

            dragStartX = event.clientX;
            dragStartY = event.clientY;

            offsetStartX = offsetX;
            offsetStartY = offsetY;
        }
    );


    canvas.addEventListener(
        "pointermove",
        function (event) {
            if (!dragging || !image) {
                return;
            }

            const rect = canvas.getBoundingClientRect();

            const scaleX =
                canvas.width / rect.width;

            const scaleY =
                canvas.height / rect.height;

            offsetX =
                offsetStartX
                + (event.clientX - dragStartX)
                * scaleX;

            offsetY =
                offsetStartY
                + (event.clientY - dragStartY)
                * scaleY;

            draw();
        }
    );


    function stopDragging() {
        dragging = false;

        canvas.classList.remove(
            "is-dragging"
        );
    }


    canvas.addEventListener(
        "pointerup",
        stopDragging
    );

    canvas.addEventListener(
        "pointercancel",
        stopDragging
    );


    btnGuardar.addEventListener(
        "click",
        async function () {
            if (!image) {
                setStatus(
                    "Selecciona una imagen antes de guardar.",
                    "error"
                );

                return;
            }

            if (!saveUrl) {
                setStatus(
                    "No se encontró la ruta para guardar la imagen.",
                    "error"
                );

                return;
            }

            btnGuardar.disabled = true;

            btnGuardar.innerHTML =
                '<span class="spinner-border spinner-border-sm"></span> Guardando...';

            setStatus(
                "Procesando imagen..."
            );

            canvas.toBlob(
                async function (blob) {
                    if (!blob) {
                        setStatus(
                            "No se pudo procesar la imagen.",
                            "error"
                        );

                        btnGuardar.disabled = false;

                        btnGuardar.innerHTML =
                            '<i class="bi bi-check2-circle"></i> Guardar imagen';

                        return;
                    }

                    const formData = new FormData();

                    formData.append(
                        "imagen",
                        blob,
                        "producto.png"
                    );

                    try {
                        const response = await fetch(
                            saveUrl,
                            {
                                method: "POST",

                                headers: {
                                    "X-CSRFToken": getCookie(
                                        "csrftoken"
                                    ),
                                    "X-Requested-With":
                                        "XMLHttpRequest",
                                },

                                body: formData,
                            }
                        );

                        await readJsonResponse(response);

                        setStatus(
                            "Imagen guardada correctamente.",
                            "success"
                        );

                        setTimeout(
                            function () {
                                window.location.reload();
                            },
                            350
                        );

                    } catch (error) {
                        console.error(error);

                        setStatus(
                            error.message
                            || "No se pudo guardar la imagen.",
                            "error"
                        );

                        btnGuardar.disabled = false;

                        btnGuardar.innerHTML =
                            '<i class="bi bi-check2-circle"></i> Guardar imagen';
                    }

                },
                "image/png",
                1
            );
        }
    );


    document.addEventListener(
        "click",
        async function (event) {
            const button = event.target.closest(
                ".js-product-image-delete"
            );

            if (!button) {
                return;
            }

            event.preventDefault();

            const productName = (
                button.dataset.productName
                || "este producto"
            );

            const url = (
                button.dataset.deleteUrl
                || ""
            );

            if (!url) {
                return;
            }

            const confirmed = await window.SiPREsModal.confirmar({
                titulo: "Eliminar imagen",
                mensaje: `¿Eliminar la imagen de "${productName}"?\n\nTambién dejará de mostrarse en futuras cotizaciones.`,
                variante: "danger",
                textoConfirmar: "Eliminar",
            });

            if (!confirmed) {
                return;
            }

            button.disabled = true;

            try {
                const response = await fetch(
                    url,
                    {
                        method: "POST",

                        headers: {
                            "X-CSRFToken": getCookie(
                                "csrftoken"
                            ),
                            "X-Requested-With":
                                "XMLHttpRequest",
                        },
                    }
                );

                await readJsonResponse(response);

                window.location.reload();

            } catch (error) {
                console.error(error);

                window.SiPREsModal.informar({
                    titulo: "No se pudo eliminar",
                    mensaje: error.message || "No se pudo eliminar la imagen.",
                    variante: "danger",
                });

                button.disabled = false;
            }
        }
    );


    modalEl.addEventListener(
        "hidden.bs.modal",
        function () {
            resetEditor();

            saveUrl = "";
            deleteUrl = "";

            nombreProducto.textContent = "";
        }
    );
});
