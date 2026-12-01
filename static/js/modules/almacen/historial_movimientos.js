/* Historial: búsqueda AJAX en TODO el conjunto paginado por Django; sin tocar la vista. */
(function () {
  'use strict';

  function startHistorial() {
    const root = document.getElementById('historialMovimientosRoot');
    if (!root || root.dataset.historialReady === '1') return;
    const form = root.querySelector('#historialFiltrosForm');
    const search = root.querySelector('#historialQ');
    const status = root.querySelector('#historialSearchStatus');
    const reset = root.querySelector('#historialLimpiar');
    const modal = root.querySelector('#historialFiltrosModal');
    const badge = root.querySelector('#historialFiltrosBadge');
    if (!form || !search || !status || !reset || !modal || !badge) return;
    root.dataset.historialReady = '1';

    let debounce = null;
    let activeController = null;
    let requestSequence = 0;
    let appliedFilters = new URLSearchParams(new FormData(form));

    function setStatus(text, state) {
      status.textContent = text;
      status.dataset.state = state || '';
    }

    function searchUrl(useDraftFilters) {
      const params = useDraftFilters
        ? new URLSearchParams(new FormData(form))
        : new URLSearchParams(appliedFilters);
      params.set('q', search.value);
      params.set('embed', '1');
      params.delete('page');
      const url = new URL(form.action, window.location.origin);
      url.search = params.toString();
      return url;
    }

    function updateFiltersBadge() {
      const n = ['tipo', 'vale', 'desde', 'hasta'].reduce((count, name) => {
        const control = form.elements.namedItem(name);
        return count + (control && control.value.trim() ? 1 : 0);
      }, 0);
      badge.textContent = String(n);
      badge.hidden = n === 0;
    }

    function syncForm(url) {
      const params = url.searchParams;
      search.value = params.get('q') || '';
      ['tipo', 'vale', 'desde', 'hasta', 'producto'].forEach(function (name) {
        const field = form.elements.namedItem(name);
        if (field) field.value = params.get(name) || '';
      });
      updateFiltersBadge();
    }

    function hideModal() {
      if (typeof window.bootstrap !== 'undefined' && window.bootstrap.Modal) {
        const instance = window.bootstrap.Modal.getInstance(modal);
        if (instance) instance.hide();
      }
    }

    async function showResults(url, closeFilters) {
      clearTimeout(debounce);
      if (activeController) activeController.abort();
      const controller = new AbortController();
      activeController = controller;
      const sequence = ++requestSequence;
      const results = root.querySelector('#historialResultados');
      if (results) results.setAttribute('aria-busy', 'true');
      setStatus('Buscando movimientos…');

      try {
        const response = await fetch(url.toString(), {
          method: 'GET',
          credentials: 'same-origin',
          headers: { 'X-Requested-With': 'XMLHttpRequest' },
          signal: controller.signal
        });
        if (!response.ok) throw new Error('HTTP ' + response.status);
        const html = await response.text();
        if (sequence !== requestSequence || !root.isConnected) return;
        const page = new DOMParser().parseFromString(html, 'text/html');
        const newResults = page.getElementById('historialResultados');
        const oldResults = root.querySelector('#historialResultados');
        if (!newResults || !oldResults) throw new Error('La respuesta no contiene la tabla esperada.');
        oldResults.replaceWith(document.importNode(newResults, true));
        appliedFilters = new URLSearchParams(url.search);
        syncForm(url);
        setStatus('');
        if (closeFilters) hideModal();
      } catch (error) {
        if (error.name !== 'AbortError' && sequence === requestSequence) {
          console.error('Historial de movimientos:', error);
          setStatus('No se pudo actualizar la búsqueda. Presiona Enter para consultar.', 'error');
        }
      } finally {
        if (sequence === requestSequence) {
          const current = root.querySelector('#historialResultados');
          if (current) current.setAttribute('aria-busy', 'false');
          activeController = null;
        }
      }
    }

    search.addEventListener('input', function () {
      clearTimeout(debounce);
      // Invalida respuestas previas incluso durante el intervalo de espera.
      requestSequence++;
      if (activeController) activeController.abort();
      debounce = setTimeout(function () { showResults(searchUrl(), false); }, 270);
    });

    form.addEventListener('submit', function (event) {
      event.preventDefault();
      showResults(searchUrl(true), true);
    });

    root.addEventListener('click', function (event) {
      const resetLink = event.target.closest('#historialLimpiar');
      if (resetLink) {
        event.preventDefault();
        const url = new URL(reset.href, window.location.origin);
        showResults(url, true);
        return;
      }
      const navLink = event.target.closest('a[data-historial-nav]');
      if (navLink && root.contains(navLink) && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey && event.button === 0) {
        event.preventDefault();
        showResults(new URL(navLink.href, window.location.origin), false);
      }
    });

    // Descartar cambios no aplicados cuando se cierra el modal.
    modal.addEventListener('hidden.bs.modal', function () {
      const url = new URL(form.action, window.location.origin);
      url.search = appliedFilters.toString();
      syncForm(url);
    });

    updateFiltersBadge();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', startHistorial, { once: true });
  } else {
    startHistorial();
  }
})();
