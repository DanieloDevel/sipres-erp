"""SEC-04: contadores compartidos, ventanas fijas y actualizaciones atómicas."""
import unicodedata
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.db.models import F
from django.utils import timezone
from django.utils.crypto import salted_hmac
from .models import LimiteAutenticacion


def clave(tipo, valor):
    return salted_hmac("sipres-sec04-" + tipo, valor, algorithm="sha256").hexdigest()


def normalizar(valor):
    return unicodedata.normalize("NFKC", valor.strip()).casefold()


def origen(request):
    # No confiar en X-Forwarded-For ni X-Real-IP proporcionados por clientes.
    # Tras Nginx, REMOTE_ADDR puede ser el proxy compartido.
    return request.META.get("REMOTE_ADDR") or "desconocido"


def identidad_usuario(nombre):
    User = get_user_model()
    campo = User.USERNAME_FIELD
    original = unicodedata.normalize("NFKC", nombre.strip())
    if len(original) <= User._meta.get_field(campo).max_length:
        pk = User._default_manager.filter(**{campo: original}).values_list("pk", flat=True).first()
        if pk is not None:
            return "id:" + str(pk)
    return "nombre:" + normalizar(nombre)


def identidad_correo(correo):
    from apps.recursos_humanos.models import Trabajador
    ids = list(Trabajador.objects.filter(correo__iexact=correo.strip(), usuario__isnull=False,
                                       activo=True, usuario__is_active=True).exclude(
        estado_laboral__in=["BAJA", "FINIQUITADO"]).values_list("usuario_id", flat=True)[:2])
    return "id:" + str(ids[0]) if len(ids) == 1 else "correo:" + normalizar(correo)


def consumir(k, maximo, segundos):
    """Reserva un intento antes de autenticar; devuelve vencimiento o None.

    UPDATE condicional evita perder incrementos entre procesos. La fecha no se
    extiende por solicitudes rechazadas. El éxito puede devolver su reserva.
    """
    ahora = timezone.now()
    vence = ahora + timedelta(seconds=segundos)
    qs = LimiteAutenticacion.objects.filter(clave=k)
    LimiteAutenticacion.objects.get_or_create(clave=k, defaults={"intentos": 0, "vence": vence})
    if qs.filter(vence__lte=ahora).update(intentos=1, vence=vence):
        return vence
    # Fijar la ventana observada impide cargar o liberar una reserva en otra ventana.
    actual = qs.values_list("vence", flat=True).first()
    if actual is not None and actual > ahora and qs.filter(vence=actual, intentos__lt=maximo).update(intentos=F("intentos")+1):
        return actual
    return None


def liberar(k, vence):
    LimiteAutenticacion.objects.filter(clave=k, vence=vence, intentos__gt=0).update(intentos=F("intentos")-1)


def limpiar_vencidos():
    ahora = timezone.now()
    ids = list(LimiteAutenticacion.objects.filter(vence__lte=ahora).order_by("vence").values_list("pk", flat=True)[:100])
    if ids:
        LimiteAutenticacion.objects.filter(pk__in=ids, vence__lte=ahora).delete()


def reservar_login(request):
    # Límite amplio por origen porque el proxy puede representar toda la oficina.
    if consumir(clave("login-origen", origen(request)), 600, 900) is None:
        return None
    limpiar_vencidos()
    k = clave("login-cuenta", identidad_usuario(request.POST.get("username", "")))
    v = consumir(k, 8, 900)
    return (k, v) if v is not None else None


def permitir_recuperacion(request, correo):
    if consumir(clave("reset-origen", origen(request)), 60, 900) is None:
        return False
    limpiar_vencidos()
    return consumir(clave("reset-correo", identidad_correo(correo)), 1, 60) is not None
