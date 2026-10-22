import hashlib
import re
import unicodedata
from collections import Counter
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from apps.ventas.models import RevisionPropuestaSiteSurvey


def _normalizar(valor):
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", texto).strip()


def clave_propuesta(sugerencia):
    contenido = "|".join(
        [
            _normalizar(sugerencia.get("tipo_detectado")),
            _normalizar(sugerencia.get("texto_original") or sugerencia.get("texto")),
            _normalizar(sugerencia.get("cantidad")),
            _normalizar(sugerencia.get("unidad")),
        ]
    )
    return hashlib.sha256(contenido.encode("utf-8")).hexdigest()


def snapshot_propuesta(sugerencia):
    return {
        "texto_original": str(sugerencia.get("texto_original") or ""),
        "texto": str(sugerencia.get("texto") or ""),
        "cantidad": str(sugerencia.get("cantidad") or "1.00"),
        "unidad": str(sugerencia.get("unidad") or "PZA"),
        "tipo_detectado": str(sugerencia.get("tipo_detectado") or "MATERIAL"),
        "requiere_confirmacion": bool(sugerencia.get("requiere_confirmacion")),
        "origen_cantidad": str(sugerencia.get("origen_cantidad") or "TEXTO"),
    }


def _firma_concepto(*, texto, cantidad, unidad):
    """Firma compatible para enlazar partidas heredadas sin revisión."""
    try:
        cantidad_normalizada = format(Decimal(str(cantidad)).normalize(), "f")
    except (InvalidOperation, TypeError, ValueError):
        cantidad_normalizada = _normalizar(cantidad)
    return (
        _normalizar(texto),
        cantidad_normalizada,
        _normalizar(unidad),
    )


def presentar_propuestas(*, site_survey, cotizacion, sugerencias):
    sugerencias = list(sugerencias)
    revisiones = {
        revision.clave: revision
        for revision in RevisionPropuestaSiteSurvey.objects.filter(
            site_survey=site_survey, cotizacion=cotizacion
        ).select_related("detalle", "revisada_por", "recuperada_por")
    }
    detalles_activos = list(
        cotizacion.detalles.filter(
            activo=True, descripcion_original_site_survey__isnull=False
        ).exclude(descripcion_original_site_survey="")
    )
    detalles_incorporados = {
        _firma_concepto(
            texto=detalle.descripcion_original_site_survey,
            cantidad=detalle.cantidad,
            unidad=detalle.unidad,
        ): detalle
        for detalle in detalles_activos
    }
    detalles_por_texto = {
        _normalizar(detalle.descripcion_original_site_survey): detalle
        for detalle in detalles_activos
    }
    cantidad_detalles_por_texto = Counter(
        _normalizar(detalle.descripcion_original_site_survey)
        for detalle in detalles_activos
    )
    cantidad_propuestas_por_texto = Counter(
        _normalizar(propuesta.get("texto_original")) for propuesta in sugerencias
    )
    resultado = []
    claves_presentes = set()
    for propuesta in sugerencias:
        propuesta = dict(propuesta)
        clave = clave_propuesta(propuesta)
        firma_propuesta = _firma_concepto(
            texto=propuesta.get("texto_original"),
            cantidad=propuesta.get("cantidad"),
            unidad=propuesta.get("unidad"),
        )
        texto_normalizado = _normalizar(propuesta.get("texto_original"))
        detalle_heredado = detalles_incorporados.get(firma_propuesta)
        if (
            not detalle_heredado
            and cantidad_propuestas_por_texto[texto_normalizado] == 1
            and cantidad_detalles_por_texto[texto_normalizado] == 1
        ):
            # Compatibilidad con partidas creadas antes de existir
            # RevisionPropuestaSiteSurvey. Si el texto no es unívoco no se
            # infiere la relación, porque podría ocultar otra cantidad.
            detalle_heredado = detalles_por_texto.get(texto_normalizado)
        claves_presentes.add(clave)
        revision = revisiones.get(clave)
        if revision:
            estado = revision.estado
            # INCORPORADA describe el estado vigente, no solamente que alguna
            # vez se creó una partida. Una referencia nula o inactiva puede
            # quedar por eliminaciones anteriores o por datos históricos.
            if (
                estado == RevisionPropuestaSiteSurvey.Estado.INCORPORADA
                and (
                    not revision.detalle_id
                    or not revision.detalle.activo
                    or revision.detalle.cotizacion_id != cotizacion.pk
                )
            ):
                estado = RevisionPropuestaSiteSurvey.Estado.PENDIENTE
        elif detalle_heredado:
            estado = RevisionPropuestaSiteSurvey.Estado.INCORPORADA
        else:
            estado = RevisionPropuestaSiteSurvey.Estado.PENDIENTE
        detalle_incorporado = (
            revision.detalle
            if revision and estado == RevisionPropuestaSiteSurvey.Estado.INCORPORADA
            else detalle_heredado
        )
        requiere_correccion_incorporada = False
        if detalle_incorporado and estado == RevisionPropuestaSiteSurvey.Estado.INCORPORADA:
            try:
                cantidad_distinta = Decimal(str(propuesta.get("cantidad"))) != detalle_incorporado.cantidad
            except (InvalidOperation, TypeError, ValueError):
                cantidad_distinta = False
            unidades_metro = {"M", "MT", "MTS", "ML", "METRO", "METROS"}
            unidad_propuesta = str(propuesta.get("unidad") or "").strip().upper()
            unidad_detalle = str(detalle_incorporado.unidad or "").strip().upper()
            unidad_distinta = (
                unidad_propuesta != unidad_detalle
                and not {unidad_propuesta, unidad_detalle}.issubset(unidades_metro)
            )
            requiere_correccion_incorporada = cantidad_distinta or unidad_distinta
        propuesta.update(
            clave=clave,
            estado_revision=estado,
            agregada=estado == RevisionPropuestaSiteSurvey.Estado.INCORPORADA,
            descartada=estado == RevisionPropuestaSiteSurvey.Estado.DESCARTADA,
            pendiente=estado == RevisionPropuestaSiteSurvey.Estado.PENDIENTE,
            revision=revision,
            detalle_incorporado=detalle_incorporado,
            requiere_correccion_incorporada=requiere_correccion_incorporada,
        )
        resultado.append(propuesta)

    # Las propuestas que ya no vienen en el Site Survey actual siguen siendo
    # parte de la trazabilidad. Se presentan desde su snapshot inmutable, sin
    # volverlas a considerar pendientes ni reconstruirlas desde datos actuales.
    for clave, revision in revisiones.items():
        if clave in claves_presentes:
            continue
        propuesta = dict(revision.propuesta_snapshot or {})
        propuesta.setdefault("texto_original", "")
        propuesta.setdefault("texto", propuesta["texto_original"])
        propuesta.setdefault("cantidad", "1.00")
        propuesta.setdefault("unidad", "PZA")
        propuesta.setdefault("tipo_detectado", "MATERIAL")
        propuesta.update(
            clave=clave,
            estado_revision=revision.estado,
            agregada=revision.estado == RevisionPropuestaSiteSurvey.Estado.INCORPORADA,
            descartada=revision.estado == RevisionPropuestaSiteSurvey.Estado.DESCARTADA,
            pendiente=False,
            revision=revision,
            coincidencias=[],
            historica=True,
        )
        resultado.append(propuesta)
    return resultado


def registrar_revision(*, site_survey, cotizacion, sugerencia, estado, usuario, detalle=None):
    clave = sugerencia.get("clave_revision") or clave_propuesta(sugerencia)
    revision, _ = RevisionPropuestaSiteSurvey.objects.update_or_create(
        site_survey=site_survey,
        cotizacion=cotizacion,
        clave=clave,
        defaults={
            "estado": estado,
            "propuesta_snapshot": snapshot_propuesta(sugerencia),
            "detalle": detalle,
            "revisada_por": usuario,
            "revisada_en": timezone.now(),
        },
    )
    return revision


def recuperar_propuesta(*, revision, usuario):
    revision.estado = RevisionPropuestaSiteSurvey.Estado.PENDIENTE
    revision.recuperada_por = usuario
    revision.recuperada_en = timezone.now()
    revision.save(
        update_fields=["estado", "recuperada_por", "recuperada_en", "actualizado_en"]
    )
    return revision


def liberar_revisiones_de_detalle(*, detalle, usuario=None):
    """Devuelve a pendientes las propuestas incorporadas por esta partida.

    La revisión se conserva como historial y solamente se desvincula de la
    partida que va a eliminarse. El bloqueo evita que una incorporación
    simultánea deje dos partidas activas para la misma propuesta.
    """
    revisiones = list(
        RevisionPropuestaSiteSurvey.objects.select_for_update().filter(
            cotizacion_id=detalle.cotizacion_id,
            detalle_id=detalle.pk,
            estado=RevisionPropuestaSiteSurvey.Estado.INCORPORADA,
        )
    )
    if not revisiones:
        return []

    ahora = timezone.now()
    for revision in revisiones:
        revision.estado = RevisionPropuestaSiteSurvey.Estado.PENDIENTE
        revision.detalle = None
        revision.recuperada_por = usuario
        revision.recuperada_en = ahora
        revision.save(
            update_fields=[
                "estado",
                "detalle",
                "recuperada_por",
                "recuperada_en",
                "actualizado_en",
            ]
        )
    return revisiones
