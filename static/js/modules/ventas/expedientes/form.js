document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector("[data-expediente-form='true']");

    if (!form) {
        return;
    }

    const clienteSelect = document.getElementById("id_cliente");
    const contactoSelect = document.getElementById("id_contacto");
    const direccionSelect = document.getElementById("id_direccion_servicio");
    const telefonoInput = document.getElementById("id_telefono_contacto");
    const correoInput = document.getElementById("id_correo_contacto");
    let clienteActual = null;

    const url = form.dataset.clienteOpcionesUrl;

    if (!clienteSelect || !contactoSelect || !direccionSelect || !url) {
        return;
    }

    function limpiarSelect(select, placeholder) {
        select.innerHTML = "";

        const option = document.createElement("option");
        option.value = "";
        option.textContent = placeholder;
        select.appendChild(option);
    }

    function agregarOption(select, value, label, extraData = {}) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = label;

        Object.keys(extraData).forEach(function (key) {
            option.dataset[key] = extraData[key] || "";
        });

        select.appendChild(option);
    }

    function bloquearDependientes(bloquear) {
        contactoSelect.disabled = bloquear;
        direccionSelect.disabled = bloquear;

        if (correoInput) {
            correoInput.readOnly = false;
        }
    }

    async function cargarOpcionesCliente(clienteId, mantenerContacto = "", mantenerDireccion = "") {
        limpiarSelect(contactoSelect, "---------");
        limpiarSelect(direccionSelect, "---------");

        clienteActual = null;

        if (!clienteId) {
            bloquearDependientes(true);
            return;
        }

        bloquearDependientes(true);

        try {
            const response = await fetch(`${url}?cliente_id=${encodeURIComponent(clienteId)}`, {
                headers: {
                    "X-Requested-With": "XMLHttpRequest"
                }
            });

            const data = await response.json();

            if (!data.ok) {
                bloquearDependientes(false);
                return;
            }

            clienteActual = data.cliente || null;

            data.contactos.forEach(function (contacto) {
                agregarOption(
                    contactoSelect,
                    contacto.id,
                    contacto.label,
                    {
                        correo: contacto.correo,
                        telefono: contacto.telefono
                    }
                );
            });

            data.direcciones.forEach(function (direccion) {
                agregarOption(
                    direccionSelect,
                    direccion.id,
                    direccion.label,
                    {
                        direccion: direccion.direccion,
                        ciudad: direccion.ciudad,
                        estado: direccion.estado
                    }
                );
            });

            if (mantenerContacto) {
                contactoSelect.value = mantenerContacto;
            } else if (data.contactos.length === 1) {
                contactoSelect.value = data.contactos[0].id;
            } else {
                const principal = data.contactos.find(function (contacto) {
                    return contacto.principal;
                });

                if (principal) {
                    contactoSelect.value = principal.id;
                }
            }

            if (mantenerDireccion) {
                direccionSelect.value = mantenerDireccion;
            } else if (data.direcciones.length === 1) {
                direccionSelect.value = data.direcciones[0].id;
            } else {
                const principalDireccion = data.direcciones.find(function (direccion) {
                    return direccion.principal;
                });

                if (principalDireccion) {
                    direccionSelect.value = principalDireccion.id;
                }
            }

            actualizarDatosContacto();
            bloquearDependientes(false);

        } catch (error) {
            console.error("Error cargando datos del cliente:", error);
            bloquearDependientes(false);
        }
    }

    function actualizarDatosContacto() {
        const selectedOption = contactoSelect.options[contactoSelect.selectedIndex];
        const correoCliente = clienteActual ? (clienteActual.correo || "") : "";
        const telefonoCliente = clienteActual ? (clienteActual.telefono || "") : "";

        if (correoInput) {
            correoInput.value = selectedOption
                ? (selectedOption.dataset.correo || correoCliente)
                : correoCliente;
        }

        if (telefonoInput) {
            telefonoInput.value = selectedOption
                ? (selectedOption.dataset.telefono || telefonoCliente)
                : telefonoCliente;
        }
    }

    clienteSelect.addEventListener("change", function () {
        cargarOpcionesCliente(clienteSelect.value);
    });

    contactoSelect.addEventListener("change", function () {
        actualizarDatosContacto();
    });

    const contactoInicial = contactoSelect.value;
    const direccionInicial = direccionSelect.value;

    if (clienteSelect.value) {
        cargarOpcionesCliente(clienteSelect.value, contactoInicial, direccionInicial);
    } else {
        bloquearDependientes(true);
    }
});
