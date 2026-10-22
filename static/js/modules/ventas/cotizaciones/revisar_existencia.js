document.addEventListener("DOMContentLoaded", function () {
    const modalElement = document.getElementById("modalExistenciaAlmacen");
    const contenido = document.getElementById("contenidoExistenciaAlmacen");

    if (!modalElement || !contenido || typeof bootstrap === "undefined") {
        return;
    }

    const modal = bootstrap.Modal.getOrCreateInstance(modalElement);

    function escapar(valor) {
        const elemento = document.createElement("span");
        elemento.textContent = valor === null || valor === undefined ? "" : String(valor);
        return elemento.innerHTML;
    }

    function cantidad(valor) {
        const numero = Number(valor);
        return Number.isFinite(numero)
            ? numero.toLocaleString("es-MX", { maximumFractionDigits: 2 })
            : escapar(valor);
    }

    function claseEstado(clave) {
        return {
            SUFICIENTE: "sipres-badge sipres-badge--success",
            PARCIAL: "sipres-badge sipres-badge--warning",
            SIN_EXISTENCIA: "sipres-badge sipres-badge--danger",
            NO_DISPONIBLE: "sipres-badge sipres-badge--muted",
        }[clave] || "sipres-badge sipres-badge--muted";
    }

    function renderizar(data) {
        const ubicaciones = data.existencias.length
            ? data.existencias.map(function (existencia) {
                const ubicacion = existencia.ubicacion;
                const almacen = existencia.almacen;
                const detalles = [
                    ubicacion.rack,
                    ubicacion.espacio ? `Espacio ${ubicacion.espacio}` : "",
                    ubicacion.nivel ? `Nivel ${ubicacion.nivel}` : "",
                ].filter(Boolean).join(" · ");

                return `
                    <div class="sipres-card p-3 mb-2">
                        <div class="d-flex flex-wrap justify-content-between gap-2">
                            <div>
                                <strong>${escapar(almacen.empresa)} · ${escapar(almacen.nombre)}</strong>
                                <div class="text-muted small">${escapar(ubicacion.etiqueta)}</div>
                                ${detalles ? `<div class="small mt-1">${escapar(detalles)}</div>` : ""}
                            </div>
                            <div class="text-end">
                                <div class="text-muted small">Disponible</div>
                                <strong>${cantidad(existencia.cantidad_disponible)}</strong>
                            </div>
                        </div>
                    </div>`;
            }).join("")
            : '<div class="sipres-alert mb-0">No hay existencias operativas registradas.</div>';

        contenido.innerHTML = `
            <div class="mb-3">
                <div class="text-muted small">Producto</div>
                <h3 class="h5 mb-1">${escapar(data.producto.nombre)}</h3>
                <div class="text-muted small">${escapar(data.producto.codigo)}</div>
            </div>
            <div class="row g-2 mb-3">
                <div class="col-6 col-md-3"><div class="sipres-card p-3 h-100"><small class="text-muted">Cantidad cotizada</small><div class="fs-5 fw-semibold">${cantidad(data.detalle.cantidad_cotizada)}</div></div></div>
                <div class="col-6 col-md-3"><div class="sipres-card p-3 h-100"><small class="text-muted">Stock total</small><div class="fs-5 fw-semibold">${cantidad(data.stock.total)}</div></div></div>
                <div class="col-6 col-md-3"><div class="sipres-card p-3 h-100"><small class="text-muted">Reservado</small><div class="fs-5 fw-semibold">${cantidad(data.stock.reservado)}</div></div></div>
                <div class="col-6 col-md-3"><div class="sipres-card p-3 h-100"><small class="text-muted">Disponible</small><div class="fs-5 fw-semibold">${cantidad(data.stock.disponible)}</div></div></div>
            </div>
            <div class="d-flex align-items-center gap-2 mb-3">
                <span class="text-muted">Estado:</span>
                <span class="${claseEstado(data.estado.clave)}">${escapar(data.estado.etiqueta)}</span>
                ${data.estado.mensaje ? `<span class="small text-muted">${escapar(data.estado.mensaje)}</span>` : ""}
            </div>
            <h3 class="h6">Ubicaciones</h3>
            ${ubicaciones}
            <div class="sipres-alert mt-3 mb-0">
                <i class="bi bi-info-circle me-1"></i>${escapar(data.aviso)}
            </div>`;
    }

    document.addEventListener("click", async function (event) {
        const boton = event.target.closest(".js-revisar-existencia");
        if (!boton) {
            return;
        }

        contenido.innerHTML = `
            <div class="text-center py-5 text-muted" role="status">
                <span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>
                Consultando existencia actual...
            </div>`;
        modal.show();

        try {
            const response = await fetch(boton.dataset.existenciaUrl, {
                headers: { "X-Requested-With": "XMLHttpRequest" },
                credentials: "same-origin",
            });
            const data = await response.json();
            if (!response.ok || !data.ok) {
                throw new Error(data.message || "No fue posible consultar la existencia.");
            }
            renderizar(data);
        } catch (error) {
            contenido.innerHTML = `
                <div class="sipres-alert sipres-alert--danger mb-0">
                    ${escapar(error.message || "No fue posible consultar la existencia.")}
                </div>`;
        }
    });
});
