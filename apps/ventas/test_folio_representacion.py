from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.ventas.models import (
    Cliente,
    Cotizacion,
    ExpedienteServicio,
    RegistroFolioCotizacion,
    SerieFolioCotizacion,
)


class RepresentacionFolioCotizacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="folio-representacion", password="prueba"
        )
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente de laboratorio")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="Prueba de representación de folios",
        )
        cls.serie = SerieFolioCotizacion.objects.create(
            clave="LAB_XAL",
            serie="LAB",
            sucursal="XAL",
            prefijo="LAB/XAL-",
            ancho_numerico=5,
            siguiente_consecutivo=10003,
            ultimo_consecutivo_protegido=10000,
            conciliada=True,
            confirmacion_administrativa=True,
        )

    def crear_cotizacion(self, *, consecutivo, version=1):
        cotizacion = Cotizacion(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización de laboratorio",
            consecutivo=consecutivo,
            version=version,
        )
        cotizacion._folio_asignado_por_servicio = True
        cotizacion.save()
        return cotizacion

    def vincular_registro(self, cotizacion):
        return RegistroFolioCotizacion.objects.create(
            serie_folio=self.serie,
            serie=self.serie.serie,
            sucursal=self.serie.sucursal,
            consecutivo=cotizacion.consecutivo,
            folio=self.serie.formar_folio(cotizacion.consecutivo),
            descripcion="Cotización de laboratorio",
            origen=RegistroFolioCotizacion.Origen.SIPRES,
            estado=RegistroFolioCotizacion.Estado.UTILIZADO,
            registrado_por=self.usuario,
            expediente=self.expediente,
            cotizacion=cotizacion,
        )

    def test_registro_central_define_prefijo_y_ancho_visibles(self):
        cotizacion = self.crear_cotizacion(consecutivo=10002)
        self.vincular_registro(cotizacion)
        cotizacion = Cotizacion.objects.select_related(
            "registro_folio__serie_folio"
        ).get(pk=cotizacion.pk)

        self.assertEqual(cotizacion.folio, "GDS/XAL-10002")
        self.assertEqual(cotizacion.folio_base, "LAB/XAL-10002")
        self.assertEqual(cotizacion.generar_folio(), "LAB/XAL-10002")
        self.assertEqual(cotizacion.folio_presentacion, "LAB/XAL-10002")

    def test_cotizacion_historica_sin_registro_conserva_representacion(self):
        cotizacion = self.crear_cotizacion(consecutivo=9473)

        self.assertEqual(cotizacion.folio_base, "GDS/XAL-09473")
        self.assertEqual(cotizacion.folio_presentacion, "GDS/XAL-09473")

    def test_version_conserva_folio_base_central_y_agrega_sufijo(self):
        base = self.crear_cotizacion(consecutivo=10002)
        self.vincular_registro(base)

        version = self.crear_cotizacion(consecutivo=10002, version=2)

        self.assertEqual(version.folio_base, "LAB/XAL-10002")
        self.assertEqual(version.folio_presentacion, "LAB/XAL-10002-V2")
        self.assertEqual(RegistroFolioCotizacion.objects.count(), 1)

    def test_post_copiar_version_conserva_folio_central_y_consecutivo(self):
        base = Cotizacion(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotizacion rechazada de laboratorio",
            consecutivo=10002,
            version=1,
            estado=Cotizacion.EstadoCotizacion.RECHAZADA,
        )
        base._folio_asignado_por_servicio = True
        base.save()
        registro = self.vincular_registro(base)
        self.client.force_login(self.usuario)

        respuesta_v2 = self.client.post(
            reverse("ventas:cotizacion_copiar_nueva_version", args=[base.pk])
        )

        self.assertEqual(respuesta_v2.status_code, 302)
        version_2 = Cotizacion.objects.get(consecutivo=10002, version=2)
        self.assertEqual(version_2.consecutivo, 10002)
        self.assertEqual(version_2.folio_presentacion, "LAB/XAL-10002-V2")
        self.assertEqual(RegistroFolioCotizacion.objects.count(), 1)
        registro.refresh_from_db()
        self.assertEqual(registro.cotizacion_id, base.pk)

        version_2.estado = Cotizacion.EstadoCotizacion.RECHAZADA
        version_2.save(update_fields=["estado", "actualizado_en"])
        respuesta_v3 = self.client.post(
            reverse("ventas:cotizacion_copiar_nueva_version", args=[version_2.pk])
        )

        self.assertEqual(respuesta_v3.status_code, 302)
        version_3 = Cotizacion.objects.get(consecutivo=10002, version=3)
        self.assertEqual(version_3.consecutivo, 10002)
        self.assertEqual(version_3.folio_presentacion, "LAB/XAL-10002-V3")
        self.assertEqual(RegistroFolioCotizacion.objects.count(), 1)

    def test_select_related_evita_consultas_adicionales_en_listado(self):
        central = self.crear_cotizacion(consecutivo=10002)
        self.vincular_registro(central)
        self.crear_cotizacion(consecutivo=9473)

        with self.assertNumQueries(1):
            folios = [
                cotizacion.folio_presentacion
                for cotizacion in Cotizacion.objects.select_related(
                    "registro_folio__serie_folio"
                ).order_by("consecutivo")
            ]

        self.assertEqual(folios, ["GDS/XAL-09473", "LAB/XAL-10002"])
