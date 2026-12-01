from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from apps.finanzas.models import ConfiguracionFiscalEmisor, EmisorFiscal, Prefactura
from apps.finanzas.services.formato_pdf_facturacion import documento_prefactura
from apps.finanzas.services.prefacturas import actualizar_prefactura_vinculada
from apps.finanzas.services.preparacion_vinculada import guardar_preparacion, finalizar_preparacion
from apps.finanzas.tests.test_condiciones_pago import PPD, PUE
from apps.finanzas.tests import test_prefacturacion_vinculada as fixture
from apps.sistema.models import EventoOperativo, ModuloSistema, PermisoUsuarioModulo
from apps.ventas.models import CatalogoClaveSAT

class EdicionVinculadaTests(TestCase):
    setUp = fixture.PrefacturacionVinculadaTests.setUp
    autorizar = fixture.PrefacturacionVinculadaTests.autorizar

    def preparar(self):
        self.autorizar()
        CatalogoClaveSAT.objects.get_or_create(clave=self.clave_sat.clave, defaults={"descripcion":"Servicio de prueba"})
        self.selecciones = {str(d.pk): {"clave_sat": self.clave_sat.clave, "unidad_sat": self.unidad_sat.clave} for d in self.cotizacion.detalles.filter(activo=True).order_by("partida", "pk")}
        prep = guardar_preparacion(actor=self.facturador, cotizacion_id=self.cotizacion.pk, configuracion_id=self.configuracion.pk, selecciones=self.selecciones, observaciones="", version_esperada=0, condiciones_pago=PPD)
        return finalizar_preparacion(actor=self.facturador, preparacion_id=prep.pk)

    def configuracion_alterna(self):
        emisor = EmisorFiscal.objects.create(
            rfc="AAA010101AAA",
            alias="Emisor alterno TEST",
            tipo_persona=EmisorFiscal.TipoPersona.MORAL,
            creado_por=self.facturador,
            actualizado_por=self.facturador,
        )
        return ConfiguracionFiscalEmisor.objects.create(
            emisor=emisor,
            version=1,
            estado=ConfiguracionFiscalEmisor.Estado.VIGENTE,
            razon_social="EMISOR ALTERNO SA DE CV",
            regimen_fiscal="601",
            codigo_postal_expedicion="91010",
            creada_por=self.facturador,
            actualizada_por=self.facturador,
        )

    def test_editar_mismo_documento_y_control_version(self):
        pf = self.preparar()
        originales = list(pf.conceptos.values_list("pk", "importe", "cantidad", "valor_unitario"))
        datos = dict(actor=self.facturador, prefactura_id=pf.pk, version_esperada=pf.version_contenido, configuracion_id=pf.configuracion_emisor_id, selecciones_fiscales=self.selecciones, observaciones="Correccion de prueba", condiciones_pago=PUE)
        resultado = actualizar_prefactura_vinculada(**datos)
        self.assertEqual(resultado.pk, pf.pk)
        self.assertEqual(resultado.version_contenido, pf.version_contenido + 1)
        self.assertEqual(resultado.condiciones_pago, PUE)
        self.assertEqual(resultado.total, pf.total)
        self.assertEqual(list(resultado.conceptos.values_list("pk", "importe", "cantidad", "valor_unitario")), originales)
        self.assertEqual(Prefactura.objects.count(), 1)
        with self.assertRaises(ValidationError):
            actualizar_prefactura_vinculada(**datos)
        with self.assertRaises(ValidationError):
            actualizar_prefactura_vinculada(**dict(datos, version_esperada=resultado.version_contenido, selecciones_fiscales={}))

    def test_editor_precargado_y_post(self):
        pf = self.preparar()
        alterna = self.configuracion_alterna()
        self.client.force_login(self.facturador)
        url = reverse("finanzas:prefactura_editar", kwargs={"pk":pf.pk})
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Guardar cambios de prefactura")
        self.assertEqual(r.context["prefactura_existente"].pk, pf.pk)
        self.assertContains(r, 'name="configuracion_emisor"')
        self.assertContains(r, alterna.emisor.alias)
        datos = dict(PUE, version_control=pf.version_contenido, observaciones="Cambio desde mesa", configuracion_emisor=alterna.pk)
        for pk, codigos in self.selecciones.items():
            datos["clave_"+pk] = codigos["clave_sat"]
            datos["unidad_"+pk] = codigos["unidad_sat"]
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        pf.refresh_from_db()
        self.assertEqual(pf.condiciones_pago, PUE)
        self.assertEqual(pf.configuracion_emisor, alterna)
        self.assertEqual(Prefactura.objects.count(), 1)

    def test_rechaza_actor_sin_permiso_y_permite_corregir_clave(self):
        pf = self.preparar()
        datos = dict(actor=self.facturador, prefactura_id=pf.pk, version_esperada=pf.version_contenido, configuracion_id=pf.configuracion_emisor_id, selecciones_fiscales=self.selecciones, observaciones="", condiciones_pago=PPD)
        with self.assertRaises(PermissionDenied):
            actualizar_prefactura_vinculada(**dict(datos, actor=self.sin_permiso))
        CatalogoClaveSAT.objects.get_or_create(clave="43231501", defaults={"descripcion":"Otra clave de prueba"})
        from apps.finanzas.models import RegistroCatalogoSATStaging
        RegistroCatalogoSATStaging.objects.create(lote=self.lote_clave, numero_fila=3, clave="43231501", descripcion="Otra clave de prueba")
        primer_id = next(iter(self.selecciones))
        original = pf.conceptos.order_by("numero").first()
        self.selecciones[primer_id]["clave_sat"] = "43231501"
        resultado = actualizar_prefactura_vinculada(**datos)
        original.refresh_from_db()
        self.assertEqual(original.clave_sat, "43231501")
        self.assertEqual(resultado.total, pf.total)
        self.assertEqual(Prefactura.objects.count(), 1)

    def test_cambia_emisor_en_mismo_documento_y_regenera_snapshot_pdf(self):
        pf = self.preparar()
        alterna = self.configuracion_alterna()
        conceptos_antes = list(pf.conceptos.order_by("numero").values_list(
            "numero", "descripcion", "descripcion_origen", "cantidad",
            "valor_unitario", "importe",
        ))
        huella_antes = pf.huella_contenido
        uuid_antes = pf.uuid

        resultado = actualizar_prefactura_vinculada(
            actor=self.facturador,
            prefactura_id=pf.pk,
            version_esperada=pf.version_contenido,
            configuracion_id=alterna.pk,
            selecciones_fiscales=self.selecciones,
            observaciones=pf.observaciones,
            condiciones_pago=pf.condiciones_pago,
        )

        self.assertEqual(resultado.pk, pf.pk)
        self.assertEqual(resultado.uuid, uuid_antes)
        self.assertEqual(resultado.configuracion_emisor, alterna)
        self.assertEqual(resultado.emisor, alterna.emisor)
        self.assertEqual(resultado.receptor_hash, resultado.receptor_version.huella_contenido)
        self.assertEqual(
            resultado.receptor_snapshot["rfc"],
            resultado.receptor_version.rfc,
        )
        self.assertNotEqual(resultado.huella_contenido, huella_antes)
        self.assertEqual(resultado.subtotal, pf.subtotal)
        self.assertEqual(resultado.total, pf.total)
        self.assertEqual(
            list(resultado.conceptos.order_by("numero").values_list(
                "numero", "descripcion", "descripcion_origen", "cantidad",
                "valor_unitario", "importe",
            )),
            conceptos_antes,
        )
        documento = documento_prefactura(
            resultado,
            resultado.conceptos.order_by("numero"),
        )
        self.assertEqual(documento["emisor"]["nombre"], alterna.razon_social)
        evento = EventoOperativo.objects.get(
            accion="PREFACTURA_EMISOR_CAMBIADO",
            entidad_id=str(pf.pk),
        )
        self.assertEqual(evento.antes["estado"]["configuracion_id"], self.configuracion.pk)
        self.assertEqual(evento.despues["estado"]["configuracion_id"], alterna.pk)
        self.assertEqual(Prefactura.objects.count(), 1)

    def test_rechaza_emisor_no_elegible_sin_cambios_parciales(self):
        pf = self.preparar()
        alterna = self.configuracion_alterna()
        alterna.emisor.activo = False
        alterna.emisor.save(update_fields=("activo", "actualizado_en"))
        estado_antes = (
            pf.emisor_id,
            pf.configuracion_emisor_id,
            pf.version_contenido,
            pf.huella_contenido,
        )

        with self.assertRaises(ValidationError):
            actualizar_prefactura_vinculada(
                actor=self.facturador,
                prefactura_id=pf.pk,
                version_esperada=pf.version_contenido,
                configuracion_id=alterna.pk,
                selecciones_fiscales=self.selecciones,
                observaciones=pf.observaciones,
                condiciones_pago=pf.condiciones_pago,
            )

        pf.refresh_from_db()
        self.assertEqual(
            (pf.emisor_id, pf.configuracion_emisor_id, pf.version_contenido, pf.huella_contenido),
            estado_antes,
        )
        self.assertFalse(
            EventoOperativo.objects.filter(accion="PREFACTURA_EMISOR_CAMBIADO").exists()
        )

    def test_busqueda_unidades_admite_edicion_sin_ampliar_alcance_documental(self):
        pf = self.preparar()
        modulo = ModuloSistema.objects.get(clave="FINANZAS")
        PermisoUsuarioModulo.objects.create(
            perfil=self.sin_permiso.perfil_sistema,
            modulo=modulo,
            puede_ver=True,
            puede_editar_prefactura=True,
            puede_crear_prefactura=False,
        )
        self.client.force_login(self.sin_permiso)

        response = self.client.get(
            reverse("finanzas:buscar_unidades_editor"),
            {"q": "E48"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["clave"], "E48")
        self.assertEqual(
            self.client.get(
                reverse("finanzas:prefactura_editar", kwargs={"pk": pf.pk})
            ).status_code,
            404,
        )

    def test_busqueda_unidades_rechaza_usuario_sin_creacion_ni_edicion(self):
        self.client.force_login(self.sin_permiso)
        response = self.client.get(
            reverse("finanzas:buscar_unidades_editor"),
            {"q": "E48"},
        )
        self.assertEqual(response.status_code, 403)
