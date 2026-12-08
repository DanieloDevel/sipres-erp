/* SiPREs: una cámara reutilizable, tres campos independientes; el POST sigue siendo Django. */
(() => {
  'use strict';
  const init = () => {
    const dialog = document.querySelector('[data-paq-dialog]');
    if (!dialog || dialog.dataset.initialized) return;
    dialog.dataset.initialized = '1';
    const get = name => dialog.querySelector(`[data-paq-${name}]`);
    const video = get('video'), preview = get('capture'), msg = get('camera-message');
    const shoot = get('shoot'), use = get('use'), repeat = get('repeat'), fallback = get('fallback');
    let current = null, stream = null, captured = null, captureURL = null, token = 0;
    const stop = () => {
      if (stream) stream.getTracks().forEach(t => t.stop());
      stream = null; video.pause(); video.srcObject = null;
    };
    const clear = () => {
      if (captureURL) URL.revokeObjectURL(captureURL);
      captureURL = null; captured = null; preview.removeAttribute('src'); preview.hidden = true;
    };
    const close = () => { ++token; stop(); clear(); if (dialog.open) dialog.close(); };
    function attach(card, file) {
      if (!file) return false;
      const status = card.querySelector('[data-paq-status]');
      if (file.size > 15 * 1024 * 1024) { status.textContent = 'La fotografía supera 15 MB.'; return false; }
      try {
        const dt = new DataTransfer(); dt.items.add(file);
        const input = card.querySelector('input[type=file]:not([data-paq-native-file])');
        input.files = dt.files;
        if (input.files.length !== 1) throw Error('No se adjuntó el archivo');
        input.dispatchEvent(new Event('change', {bubbles: true}));
        return true;
      } catch (_) { status.textContent = 'No se pudo adjuntar. Selecciona la foto desde el campo de archivo.'; return false; }
    }
    const alternate = text => {
      stop(); video.hidden = true; shoot.hidden = true; use.hidden = true; repeat.hidden = true;
      fallback.hidden = false; msg.textContent = text + ' Puedes usar la cámara del dispositivo o seleccionar un archivo.';
    };
    async function start() {
      const attempt = ++token;
      stop(); clear(); video.hidden = true; shoot.hidden = true; use.hidden = true; repeat.hidden = true; fallback.hidden = true;
      msg.textContent = 'Solicitando acceso a la cámara…';
      if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
        alternate('La vista previa de cámara no está disponible en este contexto.'); return;
      }
      try {
        const active = await navigator.mediaDevices.getUserMedia({audio:false, video:{facingMode:{ideal:'environment'},width:{ideal:1600},height:{ideal:1200}}});
        if (attempt !== token || !dialog.open) { active.getTracks().forEach(t=>t.stop()); return; }
        stream = active; video.srcObject = active; video.hidden = false; await video.play();
        if (attempt !== token || !dialog.open) return;
        shoot.hidden = false; msg.textContent = 'Encuadra la evidencia y pulsa Capturar.';
      } catch (_) { if (attempt === token && dialog.open) alternate('No se pudo iniciar la cámara. Revisa los permisos del navegador.'); }
    }
    document.querySelectorAll('[data-paq-foto]').forEach(card => {
      const input = card.querySelector('input[type=file]:not([data-paq-native-file])');
      const native = card.querySelector('[data-paq-native-file]');
      const image = card.querySelector('.paqueteria-foto-preview');
      const status = card.querySelector('[data-paq-status]');
      let url = null;
      input.addEventListener('change', () => {
        if (url) URL.revokeObjectURL(url); url = null; image.hidden = true; image.removeAttribute('src');
        const file = input.files[0];
        if (!file) { status.textContent = ''; return; }
        if (file.size > 15 * 1024 * 1024) { input.value = ''; status.textContent = 'La fotografía supera 15 MB.'; return; }
        status.textContent = 'Archivo listo: ' + file.name;
        url = URL.createObjectURL(file); image.src = url;
        image.onload = () => { image.hidden = false; };
        image.onerror = () => { image.hidden = true; };
      });
      native.addEventListener('change', () => { attach(card, native.files[0]); native.value = ''; });
      card.querySelector('[data-paq-camera]').addEventListener('click', () => {
        current = card;
        if (typeof dialog.showModal !== 'function') { native.click(); return; }
        dialog.showModal(); start();
      });
    });
    fallback.addEventListener('click', () => { const card = current; close(); card?.querySelector('[data-paq-native-file]').click(); });
    get('cancel').addEventListener('click', close);
    dialog.addEventListener('cancel', close);
    dialog.addEventListener('close', () => { if (!dialog.open) { ++token; stop(); clear(); } });
    window.addEventListener('pagehide', close);
    repeat.addEventListener('click', start);
    shoot.addEventListener('click', () => {
      if (!video.videoWidth || !video.videoHeight) { msg.textContent = 'La cámara aún no está lista.'; return; }
      const canvas = document.createElement('canvas');
      const scale = Math.min(1, 2048 / Math.max(video.videoWidth, video.videoHeight));
      canvas.width = Math.max(1, Math.round(video.videoWidth * scale)); canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
      canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
      const attempt = token; shoot.disabled = true;
      canvas.toBlob(blob => {
        shoot.disabled = false;
        if (attempt !== token || !dialog.open) return;
        if (!blob) { msg.textContent = 'No se pudo capturar la imagen.'; return; }
        captured = new File([blob], `evidencia-${Date.now()}.jpg`, {type:'image/jpeg'});
        captureURL = URL.createObjectURL(captured); preview.src = captureURL; preview.hidden = false;
        stop(); video.hidden = true; shoot.hidden = true; use.hidden = false; repeat.hidden = false;
        msg.textContent = 'Revisa la fotografía antes de adjuntarla.';
      }, 'image/jpeg', .92);
    });
    use.addEventListener('click', () => { if (current && attach(current, captured)) close(); else msg.textContent = 'No se pudo adjuntar la foto; usa la selección de archivo.'; });
    const classification = document.getElementById('id_clasificacion');
    const recipient = document.querySelector('[data-paq-destinatario]');
    if (classification && recipient) {
      const refresh = () => { const show = classification.value === 'TRABAJADOR'; recipient.hidden = !show; if (!show) recipient.querySelector('select').value = ''; };
      classification.addEventListener('change', refresh); refresh();
    }
    const json = document.getElementById('paqUbicacionesAutomaticas');
    const location = document.querySelector('[data-paq-ubicacion]');
    const product = document.getElementById('id_producto');
    if (json && location && product) {
      const mapping = JSON.parse(json.textContent), select = location.querySelector('select');
      const note = location.querySelector('[data-paq-ubicacion-auto]');
      const refresh = () => {
        const found = mapping[product.value];
        select.hidden = !!found; select.required = !found;
        if (found) { select.value = String(found.id); note.textContent = 'Ubicación habitual: ' + found.etiqueta; }
        else { note.textContent = ''; }
      };
      product.addEventListener('change', refresh); refresh();
    }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
