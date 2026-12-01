/* SiPREs | Almacén - Captura de fotografía general con cámara.
   No realiza peticiones ni guarda archivos: adjunta un File JPEG al input
   existente name="foto_general". El guardado sigue siendo el POST original. */
(function () {
  'use strict';

  function iniciar() {
    const form = document.getElementById('formDevolucion');
    const input = document.getElementById('fotoGeneral');
    const abrir = document.getElementById('abrirCamaraGeneral');
    const dialogo = document.getElementById('camaraGeneralDialog');
    if (!form || !input || !abrir || !dialogo || dialogo.dataset.inicializado === '1') return;
    dialogo.dataset.inicializado = '1';

    const video = document.getElementById('camaraGeneralVideo');
    const foto = document.getElementById('camaraGeneralFoto');
    const cargando = document.getElementById('camaraGeneralCargando');
    const mensaje = document.getElementById('camaraGeneralMensaje');
    const estado = document.getElementById('fotoGeneralCamaraAviso');
    const nativa = document.getElementById('camaraGeneralNativa');
    const nativaInput = document.getElementById('fotoGeneralCapturaNativa');
    const disparar = document.getElementById('dispararCamaraGeneral');
    const repetir = document.getElementById('repetirCamaraGeneral');
    const usar = document.getElementById('usarCamaraGeneral');
    const cancelar = document.getElementById('cancelarCamaraGeneral');
    const cerrar = document.getElementById('cerrarCamaraGeneral');
    const controles = [video, foto, cargando, mensaje, estado, nativa, nativaInput, disparar, repetir, usar, cancelar, cerrar];
    if (controles.some(el => !el)) return;

    const LIMITE_BYTES = 15 * 1024 * 1024; // límite de evidencia existente en Django
    const TIPOS_ACEPTADOS = new Set(['image/jpeg', 'image/png', 'image/webp']);
    let flujo = null;
    let archivoCapturado = null;
    let urlCaptura = null;
    let intento = 0;

    function decir(texto, error) {
      mensaje.textContent = texto;
      mensaje.classList.toggle('dv-cam-error', !!error);
    }

    function pararCamara() {
      if (flujo) flujo.getTracks().forEach(track => track.stop());
      flujo = null;
      video.pause();
      video.srcObject = null;
    }

    function limpiarCaptura() {
      archivoCapturado = null;
      if (urlCaptura) URL.revokeObjectURL(urlCaptura);
      urlCaptura = null;
      foto.hidden = true;
      foto.removeAttribute('src');
    }

    function mostrarVideo() {
      foto.hidden = true;
      video.hidden = false;
      cargando.hidden = false;
      disparar.hidden = false;
      disparar.disabled = true;
      repetir.hidden = true;
      usar.hidden = true;
      nativa.hidden = true;
      decir('Concede permiso a la cámara y coloca el material dentro del encuadre.');
    }

    function mostrarAlternativa(texto) {
      pararCamara();
      cargando.hidden = true;
      disparar.hidden = true;
      repetir.hidden = true;
      usar.hidden = true;
      nativa.hidden = false;
      decir(texto + ' Puedes tomar una foto con la cámara del dispositivo o elegir un archivo.', true);
    }

    async function encenderCamara() {
      const token = ++intento;
      pararCamara();
      limpiarCaptura();
      mostrarVideo();
      if (!navigator.mediaDevices?.getUserMedia || !window.isSecureContext) {
        mostrarAlternativa('Este navegador no permite la vista previa de cámara en este contexto.');
        return;
      }
      try {
        const nuevoFlujo = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: { facingMode: { ideal: 'environment' }, width: { ideal: 1600 }, height: { ideal: 1200 } },
        });
        if (token !== intento || !dialogo.open) {
          nuevoFlujo.getTracks().forEach(track => track.stop());
          return;
        }
        flujo = nuevoFlujo;
        video.srcObject = flujo;
        await video.play();
        if (token !== intento || !dialogo.open) return;
        cargando.hidden = true;
        disparar.disabled = !(video.videoWidth > 0 && video.videoHeight > 0);
        decir('Cuando se vea todo el material, pulsa «Tomar foto».');
        if (disparar.disabled) {
          video.addEventListener('loadeddata', function alCargar() {
            video.removeEventListener('loadeddata', alCargar);
            if (token === intento && dialogo.open) disparar.disabled = !(video.videoWidth > 0 && video.videoHeight > 0);
          });
        }
      } catch (error) {
        if (token !== intento || !dialogo.open) return;
        const bloqueada = error?.name === 'NotAllowedError' || error?.name === 'SecurityError';
        mostrarAlternativa(bloqueada
          ? 'Se bloqueó el acceso a la cámara. Revisa los permisos del navegador o de WorkTabs.'
          : 'No se pudo iniciar la cámara en vivo.');
      }
    }

    function adjuntarAlFormulario(archivo) {
      if (!archivo || !TIPOS_ACEPTADOS.has(archivo.type)) {
        decir('Elige una fotografía JPG, PNG o WebP válida.', true);
        return false;
      }
      if (archivo.size > LIMITE_BYTES) {
        decir('La foto supera el máximo permitido de 15 MB. Prueba con una fotografía más pequeña.', true);
        return false;
      }
      try {
        const transferencia = new DataTransfer();
        transferencia.items.add(archivo);
        input.files = transferencia.files;
        if (!input.files.length || input.files[0].name !== archivo.name) throw new Error('No se asignó la foto.');
        // El JS actual muestra la vista previa y Django mantiene name="foto_general".
        input.dispatchEvent(new Event('change', { bubbles: true }));
        estado.textContent = 'Fotografía lista: ' + archivo.name + '. Se guardará cuando registres la devolución.';
        estado.classList.add('dv-cam-file-success');
        return true;
      } catch (_error) {
        decir('El navegador no pudo adjuntar automáticamente la foto. Selecciónala desde el campo «Evidencia general».', true);
        return false;
      }
    }

    function salir() {
      ++intento;
      pararCamara();
      limpiarCaptura();
      if (dialogo.open) dialogo.close();
    }

    abrir.addEventListener('click', function () {
      if (typeof dialogo.showModal !== 'function') {
        nativaInput.click();
        return;
      }
      try {
        dialogo.showModal();
        encenderCamara();
      } catch (_error) {
        // Modal nativo no disponible o ya abierto.
        nativaInput.click();
      }
    });

    disparar.addEventListener('click', function () {
      if (!flujo || !video.videoWidth || !video.videoHeight) return;
      const escala = Math.min(1, 1600 / Math.max(video.videoWidth, video.videoHeight));
      const lienzo = document.createElement('canvas');
      lienzo.width = Math.max(1, Math.round(video.videoWidth * escala));
      lienzo.height = Math.max(1, Math.round(video.videoHeight * escala));
      const contexto = lienzo.getContext('2d');
      if (!contexto) {
        decir('Este dispositivo no pudo capturar el fotograma.', true);
        return;
      }
      contexto.drawImage(video, 0, 0, lienzo.width, lienzo.height);
      disparar.disabled = true;
      decir('Preparando fotografía…');
      lienzo.toBlob(function (blob) {
        if (!dialogo.open) return;
        if (!blob) {
          disparar.disabled = false;
          decir('No se pudo generar la fotografía. Intenta nuevamente.', true);
          return;
        }
        const ahora = new Date();
        const sello = [ahora.getFullYear(), String(ahora.getMonth() + 1).padStart(2, '0'), String(ahora.getDate()).padStart(2, '0')].join('') + '_' +
          [ahora.getHours(), ahora.getMinutes(), ahora.getSeconds()].map(x => String(x).padStart(2, '0')).join('');
        archivoCapturado = new File([blob], 'regreso_general_' + sello + '.jpg', { type: 'image/jpeg' });
        pararCamara(); // La cámara se apaga al tomar la fotografía.
        if (urlCaptura) URL.revokeObjectURL(urlCaptura);
        urlCaptura = URL.createObjectURL(archivoCapturado);
        foto.src = urlCaptura;
        foto.hidden = false;
        video.hidden = true;
        cargando.hidden = true;
        disparar.hidden = true;
        repetir.hidden = false;
        usar.hidden = false;
        decir('Comprueba la imagen. Puedes repetirla o adjuntarla como fotografía general.');
      }, 'image/jpeg', 0.86);
    });

    repetir.addEventListener('click', function () { encenderCamara(); });
    usar.addEventListener('click', function () {
      if (adjuntarAlFormulario(archivoCapturado)) salir();
    });
    nativa.addEventListener('click', function () { nativaInput.click(); });
    nativaInput.addEventListener('change', function () {
      const seleccionado = nativaInput.files?.[0];
      if (!seleccionado) return;
      if (adjuntarAlFormulario(seleccionado)) salir();
      nativaInput.value = '';
    });
    input.addEventListener('change', function () {
      const actual = input.files?.[0];
      if (actual) {
        estado.textContent = 'Fotografía lista: ' + actual.name + '. Se guardará al registrar la devolución.';
        estado.classList.add('dv-cam-file-success');
      } else {
        estado.textContent = 'Puedes elegir un archivo o tomar una fotografía con la cámara.';
        estado.classList.remove('dv-cam-file-success');
      }
    });
    [cancelar, cerrar].forEach(boton => boton.addEventListener('click', salir));
    dialogo.addEventListener('close', function () { ++intento; pararCamara(); limpiarCaptura(); });
    window.addEventListener('pagehide', function () { ++intento; pararCamara(); });
    document.addEventListener('visibilitychange', function () {
      if (document.hidden && flujo) {
        ++intento;
        pararCamara();
        if (dialogo.open) mostrarAlternativa('Se pausó la cámara al cambiar de pestaña.');
      }
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', iniciar);
  else iniciar();
})();
