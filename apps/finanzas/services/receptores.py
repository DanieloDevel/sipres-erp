"""Versionado transaccional de datos fiscales del receptor."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
from apps.ventas.models import Cliente, ClienteFiscal

from ..models import VersionDatosFiscalesCliente
from . import auditoria  # noqa: F401: registra la política de auditoría
from .permisos_prefacturas import puede_gestionar_datos_receptor


CAMPOS_FISCALES_RECEPTOR = (
    "rfc",
    "razon_social",
    "regimen_fiscal",
    "codigo_postal_fiscal",
    "domicilio_fiscal",
    "correo_facturacion",
)


def _exigir_permiso(actor):
    if not puede_gestionar_datos_receptor(actor):
        raise PermissionDenied(
            "No cuentas con permiso para gestionar los datos fiscales del receptor."
        )


def _datos_desde_cliente_fiscal(cliente_fiscal):
    return {
        campo: getattr(cliente_fiscal, campo) or ""
        for campo in CAMPOS_FISCALES_RECEPTOR
    }


def _datos_permitidos(datos):
    datos = dict(datos or {})
    desconocidos = set(datos) - set(CAMPOS_FISCALES_RECEPTOR)
    if desconocidos:
        raise ValidationError(
            "Se recibieron campos fiscales no admitidos: "
            + ", ".join(sorted(desconocidos))
        )
    return {campo: datos.get(campo, "") for campo in CAMPOS_FISCALES_RECEPTOR}


def obtener_version_vigente(cliente_id):
    return (
        VersionDatosFiscalesCliente.objects.select_related(
            "cliente", "cliente_fiscal", "creada_por"
        )
        .filter(
            cliente_id=cliente_id,
            vigencia_slot=VersionDatosFiscalesCliente.SLOT_VIGENTE,
        )
        .first()
    )


def snapshot_receptor_para_prefactura(version):
    if not isinstance(version, VersionDatosFiscalesCliente) or not version.pk:
        raise ValidationError("Selecciona una versión fiscal persistida del receptor.")
    return {
        "version_datos_fiscales_id": version.pk,
        "cliente_id": version.cliente_id,
        **({"dependencia_id": version.dependencia_id} if version.dependencia_id else {}),  # LIC-UX-LIC-23
        "version": version.version,
        **version.datos_snapshot(),
    }


def version_vigente_coincide_con_maestro(cliente_id):
    version = obtener_version_vigente(cliente_id)
    if not version:
        return False
    try:
        maestro = ClienteFiscal.objects.get(cliente_id=cliente_id)
    except ClienteFiscal.DoesNotExist:
        return False
    datos = _datos_desde_cliente_fiscal(maestro)
    temporal = VersionDatosFiscalesCliente(**datos)
    try:
        temporal.clean()
    except ValidationError:
        return False
    return version.huella_contenido == temporal.huella_contenido


@transaction.atomic
def versionar_datos_fiscales_cliente(
    *,
    actor,
    cliente_id,
    datos,
    motivo="",
    procedencia=VersionDatosFiscalesCliente.Procedencia.FINANZAS,
):
    """Actualiza el maestro y crea una instantánea; nunca reescribe el historial."""
    _exigir_permiso(actor)
    cliente = Cliente.objects.select_for_update().get(pk=cliente_id, activo=True)
    datos = _datos_permitidos(datos)
    motivo = str(motivo or "").strip()

    try:
        maestro = ClienteFiscal.objects.select_for_update().get(cliente=cliente)
    except ClienteFiscal.DoesNotExist:
        maestro = ClienteFiscal(cliente=cliente)
    if maestro.pk and not maestro.activo:
        raise ValidationError(
            "Los datos fiscales inactivos del cliente no pueden generar una versión vigente."
        )

    for campo, valor in datos.items():
        setattr(maestro, campo, valor)
    maestro.full_clean()

    actual = (
        VersionDatosFiscalesCliente.objects.select_for_update()
        .filter(cliente=cliente, vigencia_slot=VersionDatosFiscalesCliente.SLOT_VIGENTE)
        .first()
    )
    candidata = VersionDatosFiscalesCliente(
        cliente=cliente,
        cliente_fiscal=maestro,
        version=1,
        procedencia=procedencia,
        motivo=motivo,
        creada_por=actor,
        **datos,
    )
    candidata.clean()

    maestro.save()
    if actual and actual.huella_contenido == candidata.huella_contenido:
        return actual

    version = (
        VersionDatosFiscalesCliente.objects.filter(cliente=cliente).aggregate(
            maximo=Max("version")
        )["maximo"]
        or 0
    ) + 1
    if actual:
        actual.vigencia_slot = None
        actual.vigente_hasta = timezone.now()
        actual._permitir_cierre_vigencia = True
        actual.save(update_fields=("vigencia_slot", "vigente_hasta"))

    candidata.cliente_fiscal = maestro
    candidata.version = version
    candidata.save(force_insert=True)
    registrar_evento_operativo(
        modulo="FINANZAS",
        accion="DATOS_FISCALES_RECEPTOR_VERSIONADOS",
        resultado="EXITOSO",
        descripcion="Se creó una versión inmutable de los datos fiscales del receptor.",
        actor=actor,
        entidad_tipo="finanzas.VersionDatosFiscalesCliente",
        entidad_id=candidata.pk,
        entidad_etiqueta=f"Cliente fiscal {cliente.pk} · v{candidata.version}",
        antes=(
            {"estado": {"version_id": actual.pk, "version": actual.version}}
            if actual
            else {}
        ),
        despues={
            "estado": {"version_id": candidata.pk, "version": candidata.version}
        },
        referencias={
            "cliente_id": cliente.pk,
            "cliente_fiscal_id": maestro.pk,
            "version_datos_fiscales_id": candidata.pk,
        },
        metadatos={"procedencia": candidata.procedencia},
        clave_deduplicacion=(
            f"finanzas:receptor:{cliente.pk}:datos-fiscales:v{candidata.version}"
        ),
    )
    return candidata


@transaction.atomic
def versionar_desde_cliente_fiscal(
    *,
    actor,
    cliente_id,
    motivo="",
    procedencia=VersionDatosFiscalesCliente.Procedencia.VENTAS,
):
    _exigir_permiso(actor)
    try:
        Cliente.objects.select_for_update().get(pk=cliente_id, activo=True)
        maestro = ClienteFiscal.objects.select_for_update().get(
            cliente_id=cliente_id, activo=True
        )
    except ClienteFiscal.DoesNotExist as exc:
        raise ValidationError(
            "El cliente todavía no tiene datos fiscales que puedan versionarse."
        ) from exc
    return versionar_datos_fiscales_cliente(
        actor=actor,
        cliente_id=cliente_id,
        datos=_datos_desde_cliente_fiscal(maestro),
        motivo=motivo,
        procedencia=procedencia,
    )


@transaction.atomic
def versionar_receptor_dependencia(*, actor, solicitud, datos):
    from apps.licitaciones.models import DependenciaLicitacion
    from apps.licitaciones.services.facturacion import acceso_finanzas_licitacion
    from .permisos_prefacturas import puede_crear_prefactura, puede_editar_prefactura
    if not acceso_finanzas_licitacion(actor) or not (puede_editar_prefactura(actor) if solicitud.prefactura_id else puede_crear_prefactura(actor)):
        raise PermissionDenied("Sin facultad fiscal de Licitaciones.")
    if solicitud.prefactura_id and solicitud.prefactura.responsable_id != actor.pk:
        raise PermissionDenied("Solo el responsable puede editar el borrador.")
    if solicitud.expediente.estado != 'EN_CUMPLIMIENTO' or hasattr(solicitud,'factura'):
        raise ValidationError("El expediente ya no admite modificaciones fiscales.")
    dep=DependenciaLicitacion.objects.select_for_update().get(pk=solicitud.expediente.dependencia_id)
    datos=_datos_permitidos(datos)
    if str(datos.get('rfc','')).strip().upper()!=solicitud.rfc_receptor or str(dep.rfc or '').strip().upper()!=solicitud.rfc_receptor:
        raise ValidationError("El RFC debe coincidir con el confirmado en la solicitud y en la dependencia.")
    if datos.get('regimen_fiscal') not in dict(ClienteFiscal.RegimenFiscal.choices):
        raise ValidationError("Selecciona un régimen fiscal válido.")
    qs=VersionDatosFiscalesCliente.objects.select_for_update().filter(dependencia=dep)
    actual=qs.filter(vigencia_slot=VersionDatosFiscalesCliente.SLOT_VIGENTE).first()
    candidata=VersionDatosFiscalesCliente(dependencia=dep,version=1,creada_por=actor,motivo='Captura fiscal desde Licitaciones',**datos)
    candidata.clean()
    if actual and actual.huella_contenido==candidata.huella_contenido:
        return actual
    candidata.version=(qs.aggregate(maximo=Max('version'))['maximo'] or 0)+1
    if actual:
        actual.vigencia_slot=None
        actual.vigente_hasta=timezone.now()
        actual._permitir_cierre_vigencia=True
        actual.save(update_fields=('vigencia_slot','vigente_hasta'))
    candidata.save(force_insert=True)
    return candidata
