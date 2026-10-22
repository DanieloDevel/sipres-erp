import hashlib
import re
import unicodedata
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


def presentar_propuestas(*, site_survey, cotizacion, sugerencias):
    revisiones = {
        revision.clave: revision
        for revision in RevisionPropuestaSiteSurvey.objects.filter(
            site_survey=site_survey, cotizacion=cotizacion
        ).select_related("detalle", "revisada_por", "recuperada_por")
    }
    detalles_incorporados = {
        detalle.descripcion_original_site_survey: detalle
        for detalle in cotizacion.detalles.filter(
            activo=True, descripcion_original_site_survey__isnull=False
        )
        .exclude(descripcion_original_site_survey="")
    }
    textos_incorporados = set(detalles_incorporados)
    resultado = []
    claves_presentes = set()
    for propuesta in sugerencias:
        propuesta = dict(propuesta)
        clave = clave_propuesta(propuesta)
        claves_presentes.add(clave)
        revision = revisiones.get(clave)
        if revision:
            estado = revision.estado
        elif propuesta.get("texto_original") in textos_incorporados:
            estado = RevisionPropuestaSiteSurvey.Estado.INCORPORADA
        else:
            estado = RevisionPropuestaSiteSurvey.Estado.PENDIENTE
        detalle_incorporado = revision.detalle if revision else detalles_incorporados.get(
            propuesta.get("texto_original")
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
