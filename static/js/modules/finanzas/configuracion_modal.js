/* FINANZAS_CONFIG_MODAL_V1_20261118
 * Mejora progresiva: las rutas Django siguen sirviendo formularios completos
 * sin JavaScript. No altera permisos, servicios ni operaciones fiscales.
 */
(() => {
  'use strict';
  const root = document.querySelector('[data-finanzas-config-modal-root]');
  const element = document.getElementById('finanzasModalConfiguracionFiscal');
  if (!root || !element) return;

  const body = element.querySelector('.finanzas-configuracion-modal__body');
  const title = element.querySelector('#finanzasConfigModalTitle');
  const save = element.querySelector('[data-finanzas-config-guardar]');
  const detail = element.dataset.finanzasConfigDetalleUrl;
  let modal = null;
  let loadingController = null;
  let submitting = false;
  let dirty = false;
  let requestId = 0;

  const getModal = () => {
    if (!modal && window.bootstrap && window.bootstrap.Modal) {
      modal = window.bootstrap.Modal.getOrCreateInstance(element, {
        backdrop: 'static', keyboard: false
      });
    }
    return modal;
  };

  function message(text, kind = 'info') {
    const p = document.createElement('p');
    p.className = `alert alert-${kind} mb-0`;
    p.setAttribute('role', kind === 'danger' ? 'alert' : 'status');
    p.textContent = text;
    body.replaceChildren(p);
  }

  const samePath = (a, b) => {
    try {
      return new URL(a, window.location.href).pathname === new URL(b, window.location.href).pathname;
    } catch (_) { return false; }
  };

  function decorateForm(form, url) {
    // El formulario se recibe del servidor (incluye csrfmiddlewaretoken,
    // valores prellenados y mensajes de validación).
    form.id = 'finanzasConfigModalForm';
    form.method = 'post';
    form.action = url;
    form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach(el => {
      el.hidden = true;
      el.setAttribute('tabindex', '-1');
    });
    form.querySelectorAll('a').forEach(a => {
      if (/^\s*(cancelar|volver al emisor)\s*$/i.test(a.textContent || '')) {
        a.remove();
      }
    });
    body.replaceChildren(form);
    save.disabled = false;
    dirty = false;
    form.addEventListener('input', () => { dirty = true; });
    form.addEventListener('change', () => { dirty = true; });
    form.addEventListener('submit', async e => {
      e.preventDefault();
      if (submitting || !form.reportValidity()) return;
      submitting = true;
      save.disabled = true;
      const originalText = save.innerHTML;
      save.textContent = 'Guardando…';
      try {
        const response = await fetch(url, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'X-Requested-With': 'XMLHttpRequest' },
          body: new FormData(form),
          redirect: 'follow'
        });
        if (!response.ok) {
          message('No se pudo guardar. Verifica que la sesión siga activa y vuelve a intentarlo.', 'danger');
          return;
        }
        // Django redirige al detalle únicamente cuando el servicio guardó
        // correctamente. No tratar cualquier redirect (p. ej. login) como éxito.
        if (response.redirected && samePath(response.url, detail)) {
          dirty = false;
          window.location.reload();
          return;
        }
        if (response.redirected && !samePath(response.url, url)) {
          message('La sesión pudo haber expirado. Accede nuevamente antes de guardar.', 'danger');
          return;
        }
        const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
        const returnedForm = doc.querySelector('form.finanzas-form');
        if (!returnedForm) {
          message('El servidor no devolvió el formulario esperado. Puedes abrir el enlace original.', 'danger');
          return;
        }
        // Se reemplaza por el HTML ligado de Django: conserva errores
        // por campo y errores generales sin escribir datos inválidos.
        decorateForm(returnedForm, url);
        const error = body.querySelector('.invalid-feedback, .alert-danger, .errorlist');
        if (error) error.scrollIntoView({ block: 'nearest' });
      } catch (err) {
        message('No fue posible comunicarse con el servidor. Verifica la conexión antes de reintentar.', 'danger');
      } finally {
        submitting = false;
        if (document.contains(save)) {
          save.innerHTML = originalText;
          save.disabled = !body.querySelector('#finanzasConfigModalForm');
        }
      }
    }, { once: true });
  }

  async function open(link) {
    const ui = getModal();
    if (!ui) return false;
    const url = link.href;
    const action = link.dataset.finanzasConfigModal;
    title.textContent = action === 'editar' ? 'Editar configuración fiscal' : 'Nueva configuración fiscal';
    save.disabled = true;
    dirty = false;
    message('Cargando formulario…');
    const currentId = ++requestId;
    if (loadingController) loadingController.abort();
    loadingController = new AbortController();
    ui.show();
    try {
      const response = await fetch(url, {
        method: 'GET', credentials: 'same-origin', redirect: 'follow',
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
        signal: loadingController.signal
      });
      if (currentId !== requestId) return true;
      if (!response.ok || (response.redirected && !samePath(response.url, url))) {
        message('No fue posible abrir el formulario. Comprueba tus permisos y tu sesión.', 'danger');
        return true;
      }
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      const form = doc.querySelector('form.finanzas-form');
      if (!form || !form.querySelector('input[name="csrfmiddlewaretoken"]')) {
        message('No se encontró el formulario fiscal esperado. Usa la ruta directa.', 'danger');
        return true;
      }
      decorateForm(form, url);
    } catch (err) {
      if (err.name !== 'AbortError' && currentId === requestId) {
        message('No fue posible cargar el formulario. Revisa tu conexión.', 'danger');
      }
    }
    return true;
  }

  root.addEventListener('click', e => {
    const link = e.target.closest('a[data-finanzas-config-modal]');
    if (!link || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    // Degradación segura: si Bootstrap no está disponible, el enlace original funciona.
    if (!getModal()) return;
    e.preventDefault();
    open(link);
  });

  element.addEventListener('hide.bs.modal', e => {
    if (submitting) {
      e.preventDefault();
    } else if (dirty && !window.confirm('Hay cambios sin guardar. ¿Cerrar el formulario?')) {
      e.preventDefault();
    }
  });
  element.addEventListener('hidden.bs.modal', () => {
    ++requestId;
    if (loadingController) loadingController.abort();
    loadingController = null;
    save.disabled = true;
    dirty = false;
    message('Selecciona una acción para cargar el formulario.');
  });
})();
