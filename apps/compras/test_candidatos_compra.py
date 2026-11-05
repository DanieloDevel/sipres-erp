import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.almacen.models import AlmacenFisico, CategoriaAlmacen, ProductoAlmacen, UnidadMedidaAlmacen
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoUsuarioModulo

from .models import (
    AdjudicacionCompra, AdjudicacionOfertaCompra, CandidatoOfertaCompra,
    ComparativoCompra, CotizacionProveedor, DestinoSolicitudCompra,
    DelegacionAdjudicacionCompra, HistorialAdquisicionCompra, OrdenCompra,
    PartidaCotizacionProveedor, PartidaSolicitudCompra, PresentacionCandidatosCompra,
    Proveedor, SolicitudCompra, SolicitudPagoCompra, PagoExternoCompra,
)
from .services.alcances import decidir_validacion_alcance, solicitar_validacion_alcance
from .services.autorizaciones import enviar_autorizacion
from .services.candidatos import (
    devolver_presentacion_candidatos, guardar_candidato, presentar_candidatos,
)
from .services.adjudicaciones import (
    autorizar_adjudicacion, delegar_adjudicacion, guardar_adjudicacion,
    rechazar_adjudicacion,
)
from .services.cotizaciones_proveedor import preparar_comparativo, seleccionar_oferta
from .services.adquisiciones import (
    crear_ordenes_desde_adjudicacion, solicitar_pago, registrar_pago_externo,
    confirmar_proveedor,
)
from .services.destinos_recepcion import _destino_snapshot



class CandidatosCompraTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.compras = User.objects.create_user("compras-candidatos", password="test")
        cls.direccion = User.objects.create_user("direccion-candidatos", password="test")
        cls.consulta = User.objects.create_user("consulta-candidatos", password="test")
        modulo_compras, _ = ModuloSistema.objects.get_or_create(clave="COMPRAS", defaults={"nombre": "Compras"})
        modulo_direccion, _ = ModuloSistema.objects.get_or_create(clave="DIRECCION", defaults={"nombre": "Dirección"})
        for usuario in (cls.compras, cls.direccion, cls.consulta):
            PerfilUsuarioSistema.objects.create(usuario=usuario, activo=True)
        PermisoUsuarioModulo.objects.create(
            perfil=cls.compras.perfil_sistema, modulo=modulo_compras,
            puede_ver=True, puede_crear=True, puede_editar=True,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=cls.direccion.perfil_sistema, modulo=modulo_direccion,
            puede_ver=True, puede_autorizar=True,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=cls.consulta.perfil_sistema, modulo=modulo_compras, puede_ver=True,
        )
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza candidatos", clave="PZA-CAN")
        categoria = CategoriaAlmacen.objects.create(nombre="Categoría candidatos")
        cls.producto = ProductoAlmacen.objects.create(
            codigo="PRD-CAN-1", nombre="Material candidato", categoria=categoria, unidad=cls.unidad,
        )
        cls.almacen = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén candidatos")
        cls.proveedores = [
            Proveedor.objects.create(nombre=nombre, creado_por=cls.compras, actualizado_por=cls.compras)
            for nombre in ("Proveedor candidato A", "Proveedor candidato B")
        ]

    def setUp(self):
        self.solicitud = SolicitudCompra.objects.create(
            origen=SolicitudCompra.Origen.REABASTECIMIENTO,
            flujo_comercial_version=SolicitudCompra.FlujoComercial.ALCANCE_V1,
            estado=SolicitudCompra.Estado.REVISADA,
            almacen_solicitante=self.almacen, motivo="Comparar candidatos",
            solicitada_por=self.compras,
        )
        self.partida_1 = self._partida(1, "Material uno", "10")
        self.partida_2 = self._partida(2, "Material dos", "4")
        validacion, _ = solicitar_validacion_alcance(
            solicitud_id=self.solicitud.pk, usuario=self.compras,
            justificacion="Autorizar alcance", clave_idempotencia=uuid.uuid4(),
        )
        self.alcance, _ = decidir_validacion_alcance(
            validacion_id=validacion.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Alcance autorizado",
            clave_idempotencia=uuid.uuid4(),
            decisiones=[
                {"partida_id": self.partida_1.pk, "cantidad_autorizada": "6", "tratamiento_exclusion": "NO_ADQUIRIR_EN_ESTA_SOLICITUD", "justificacion": "Seis"},
                {"partida_id": self.partida_2.pk, "cantidad_autorizada": "0", "tratamiento_exclusion": "DIFERIR_A_NUEVA_SOLICITUD", "justificacion": "Diferir"},
            ],
        )

    def _partida(self, orden, descripcion, cantidad):
        return PartidaSolicitudCompra.objects.create(
            solicitud=self.solicitud, producto=self.producto, unidad=self.unidad,
            descripcion_snapshot=descripcion, unidad_snapshot="PZA-CAN",
            cantidad_solicitada=Decimal(cantidad), estado_revision="PROCEDE", orden=orden,
        )

    def _oferta(self, proveedor=None, partida=None, cantidad="6", **linea):
        cotizacion = CotizacionProveedor.objects.create(
            solicitud=self.solicitud, proveedor=proveedor or self.proveedores[0],
            modalidad=CotizacionProveedor.Modalidad.EN_LINEA,
            moneda="MXN", tratamiento_iva=CotizacionProveedor.TratamientoIVA.ADICIONAL,
            tasa_iva=Decimal("16"), tratamiento_iva_envio=CotizacionProveedor.TratamientoIVACosto.NO_APLICA,
            tratamiento_iva_otros=CotizacionProveedor.TratamientoIVACosto.NO_APLICA,
            costos_adicionales_confirmados=True, capturada_por=self.compras,
            vigencia_hasta=timezone.localdate() + timedelta(days=30),
        )
        return PartidaCotizacionProveedor.objects.create(
            cotizacion=cotizacion, partida_solicitud=partida or self.partida_1,
            cantidad_ofertada=Decimal(cantidad), precio_unitario=Decimal("100"),
            descripcion_ofertada="Oferta concreta", disponible=True, **linea,
        )

    def test_preseleccion_multiple_por_partida_e_idempotencia(self):
        ofertas = [self._oferta(proveedor=proveedor) for proveedor in self.proveedores]
        for indice, oferta in enumerate(ofertas, 1):
            candidato, creado = guardar_candidato(
                solicitud_id=self.solicitud.pk, oferta_id=oferta.pk,
                usuario=self.compras, justificacion=f"Opción {indice}",
            )
            self.assertTrue(creado)
            repetido, creado_repetido = guardar_candidato(
                solicitud_id=self.solicitud.pk, oferta_id=oferta.pk,
                usuario=self.compras, justificacion=f"Opción {indice}",
            )
            self.assertEqual(repetido.pk, candidato.pk)
            self.assertFalse(creado_repetido)
        self.assertEqual(CandidatoOfertaCompra.objects.filter(activo=True).count(), 2)

    def test_exclusion_cantidad_parcial_y_alternativa_pendiente_se_bloquean(self):
        with self.assertRaises(ValidationError):
            guardar_candidato(
                solicitud_id=self.solicitud.pk,
                oferta_id=self._oferta(partida=self.partida_2, cantidad="1").pk,
                usuario=self.compras, justificacion="Excluida",
            )
        with self.assertRaises(ValidationError):
            guardar_candidato(
                solicitud_id=self.solicitud.pk, oferta_id=self._oferta(cantidad="5").pk,
                usuario=self.compras, justificacion="No cubre alcance",
            )
        alternativa = self._oferta()
        PartidaCotizacionProveedor.objects.filter(pk=alternativa.pk).update(
            es_alternativa=True,
            estado_tecnico=PartidaCotizacionProveedor.EstadoTecnico.PENDIENTE,
        )
        alternativa.refresh_from_db()
        with self.assertRaises(ValidationError):
            guardar_candidato(
                solicitud_id=self.solicitud.pk, oferta_id=alternativa.pk,
                usuario=self.compras, justificacion="Pendiente técnica",
            )

    def test_presentacion_inmutable_idempotente_y_devolucion_versionada(self):
        oferta = self._oferta()
        guardar_candidato(
            solicitud_id=self.solicitud.pk, oferta_id=oferta.pk,
            usuario=self.compras, justificacion="Mejor condición",
        )
        clave = uuid.uuid4()
        presentacion, creada = presentar_candidatos(
            solicitud_id=self.solicitud.pk, usuario=self.compras,
            observaciones="Revisar candidato", clave_idempotencia=clave,
        )
        repetida, creada_repetida = presentar_candidatos(
            solicitud_id=self.solicitud.pk, usuario=self.compras,
            observaciones="Revisar candidato", clave_idempotencia=clave,
        )
        self.assertTrue(creada)
        self.assertFalse(creada_repetida)
        self.assertEqual(repetida.pk, presentacion.pk)
        self.assertEqual(presentacion.snapshot_candidatos["candidatos"][0]["cantidad_autorizada"], "6.00")
        with self.assertRaises(ValidationError):
            presentar_candidatos(
                solicitud_id=self.solicitud.pk, usuario=self.compras,
                observaciones="Contenido distinto", clave_idempotencia=clave,
            )
        devolver_presentacion_candidatos(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            motivo="Aclarar condiciones", clave_idempotencia=uuid.uuid4(),
        )
        nueva, _ = presentar_candidatos(
            solicitud_id=self.solicitud.pk, usuario=self.compras,
            observaciones="Versión corregida", clave_idempotencia=uuid.uuid4(),
        )
        presentacion.refresh_from_db()
        self.assertEqual(presentacion.estado, PresentacionCandidatosCompra.Estado.SUSTITUIDA)
        self.assertEqual(nueva.version, 2)

    def test_vigencia_comercial_y_cobertura_son_obligatorias(self):
        vencida = self._oferta()
        CotizacionProveedor.objects.filter(pk=vencida.cotizacion_id).update(
            vigencia_hasta=timezone.localdate() - timedelta(days=1),
        )
        vencida.cotizacion.refresh_from_db()
        with self.assertRaisesMessage(ValidationError, "vigencia"):
            guardar_candidato(
                solicitud_id=self.solicitud.pk, oferta_id=vencida.pk,
                usuario=self.compras, justificacion="Oferta vencida",
            )
        with self.assertRaisesMessage(ValidationError, "Cada partida autorizada"):
            presentar_candidatos(
                solicitud_id=self.solicitud.pk, usuario=self.compras,
                observaciones="Sin cobertura", clave_idempotencia=uuid.uuid4(),
            )

    def test_direccion_puede_consultar_y_devolver_pero_no_adjudicar(self):
        oferta = self._oferta()
        guardar_candidato(
            solicitud_id=self.solicitud.pk, oferta_id=oferta.pk,
            usuario=self.compras, justificacion="Candidato documentado",
        )
        presentacion, _ = presentar_candidatos(
            solicitud_id=self.solicitud.pk, usuario=self.compras,
            observaciones="Para revisión", clave_idempotencia=uuid.uuid4(),
        )
        self.client.force_login(self.direccion)
        detalle = self.client.get(
            reverse("direccion:presentacion_candidatos_detalle", args=[presentacion.pk])
        )
        self.assertContains(detalle, "Dirección elige ahora los proveedores ganadores")
        self.assertNotContains(detalle, "Autorizar gasto")
        respuesta = self.client.post(
            reverse("direccion:presentacion_candidatos_devolver", args=[presentacion.pk]),
            {"motivo": "Corregir vigencia", "clave_idempotencia": uuid.uuid4()},
        )
        self.assertEqual(respuesta.status_code, 302)
        presentacion.refresh_from_db()
        self.assertEqual(presentacion.estado, PresentacionCandidatosCompra.Estado.DEVUELTA)

    def test_permisos_y_rutas_historicas_no_adjudican_alcance_v1(self):
        oferta = self._oferta()
        with self.assertRaises(PermissionDenied):
            guardar_candidato(
                solicitud_id=self.solicitud.pk, oferta_id=oferta.pk,
                usuario=self.consulta, justificacion="Sin permiso",
            )
        with self.assertRaises(ValidationError):
            seleccionar_oferta(
                solicitud_id=self.solicitud.pk, partida_id=self.partida_1.pk,
                oferta_id=oferta.pk, cantidad=Decimal("6"),
                justificacion="Intento heredado", usuario=self.compras,
            )
        with self.assertRaises(ValidationError):
            preparar_comparativo(solicitud_id=self.solicitud.pk, usuario=self.compras)
        comparativo = ComparativoCompra.objects.create(solicitud=self.solicitud)
        with self.assertRaises(ValidationError):
            enviar_autorizacion(
                comparativo_id=comparativo.pk, usuario=self.compras,
                observaciones="Intento", clave_idempotencia=uuid.uuid4(),
            )
        self.client.force_login(self.consulta)
        respuesta = self.client.post(reverse("compras:candidato_oferta", args=[self.solicitud.pk]), {
            "oferta_id": oferta.pk, "accion": "AGREGAR", "justificacion": "Sin permiso",
        })
        self.assertEqual(respuesta.status_code, 403)

    def test_comparativo_muestra_solo_alcance_autorizado_y_etiqueta_candidato(self):
        oferta = self._oferta()
        guardar_candidato(
            solicitud_id=self.solicitud.pk, oferta_id=oferta.pk,
            usuario=self.compras, justificacion="Presentable",
        )
        self.client.force_login(self.compras)
        respuesta = self.client.get(reverse("compras:comparativo", args=[self.solicitud.pk]))
        self.assertContains(respuesta, "Proveedor candidato")
        self.assertContains(respuesta, "6.00 autorizada")
        self.assertNotContains(respuesta, "Material dos")
        self.assertNotContains(respuesta, "Preparar para autorización")

    def _presentacion_con_dos_candidatos(self):
        candidatos = []
        for indice, proveedor in enumerate(self.proveedores, 1):
            oferta = self._oferta(proveedor=proveedor)
            candidato, _ = guardar_candidato(
                solicitud_id=self.solicitud.pk, oferta_id=oferta.pk,
                usuario=self.compras, justificacion=f"Candidato {indice}",
            )
            candidatos.append(candidato)
        presentacion, _ = presentar_candidatos(
            solicitud_id=self.solicitud.pk, usuario=self.compras,
            observaciones="Dos opciones", clave_idempotencia=uuid.uuid4(),
        )
        return presentacion, candidatos

    def test_comparativo_direccion_muestra_candidatos_costos_y_referencia_visual(self):
        barata = self._oferta(proveedor=self.proveedores[0])
        cara = self._oferta(proveedor=self.proveedores[1])
        cara.precio_unitario = Decimal("150")
        cara.descripcion_ofertada = "Producto nuevo, mayor garantía"
        cara.save(update_fields=["precio_unitario", "descripcion_ofertada"])
        for oferta, motivo in (
            (barata, "Es la más barata"),
            (cara, "Mejor calidad y garantía"),
        ):
            guardar_candidato(
                solicitud_id=self.solicitud.pk, oferta_id=oferta.pk,
                usuario=self.compras, justificacion=motivo,
            )
        presentacion, _ = presentar_candidatos(
            solicitud_id=self.solicitud.pk, usuario=self.compras,
            observaciones="Dos propuestas comparables", clave_idempotencia=uuid.uuid4(),
        )
        url = reverse("direccion:presentacion_candidatos_detalle", args=[presentacion.pk])
        self.client.force_login(self.direccion)
        pagina = self.client.get(url)
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, "Comparativo para decisión de Dirección")
        self.assertContains(pagina, "Proveedor candidato A")
        self.assertContains(pagina, "Proveedor candidato B")
        self.assertContains(pagina, "Producto nuevo, mayor garantía")
        self.assertContains(pagina, "Es la más barata")
        self.assertContains(pagina, "Mejor calidad y garantía")
        self.assertContains(pagina, "Elegir este proveedor", count=2)
        self.assertContains(pagina, "Total de cotización completa", count=2)
        self.assertNotContains(pagina, "Solo se presentó un candidato")
        # No se exige COMPRAS/ver a Dirección ni se muta el snapshot persistido.
        presentacion.refresh_from_db()
        self.assertNotIn("referencia_visual", presentacion.snapshot_candidatos["candidatos"][0])
        self.client.force_login(self.consulta)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_direccion_puede_adjudicar_oferta_mas_cara_justificada_desde_comparativo(self):
        barata = self._oferta(proveedor=self.proveedores[0])
        cara = self._oferta(proveedor=self.proveedores[1])
        cara.precio_unitario = Decimal("150")
        cara.save(update_fields=["precio_unitario"])
        for oferta in (barata, cara):
            guardar_candidato(
                solicitud_id=self.solicitud.pk, oferta_id=oferta.pk,
                usuario=self.compras, justificacion="Para comparar en Dirección",
            )
        presentacion, _ = presentar_candidatos(
            solicitud_id=self.solicitud.pk, usuario=self.compras,
            observaciones="Selección final de Dirección", clave_idempotencia=uuid.uuid4(),
        )
        ganador_caro = CandidatoOfertaCompra.objects.get(oferta=cara)
        self.client.force_login(self.direccion)
        respuesta = self.client.post(
            reverse("direccion:presentacion_candidatos_adjudicar", args=[presentacion.pk]),
            {
                "clave_idempotencia": str(uuid.uuid4()), "accion": "AUTORIZAR",
                f"ganador_{self.partida_1.pk}": str(ganador_caro.pk),
                f"justificacion_candidato_{ganador_caro.pk}": "Se elige más caro por producto nuevo y mejor garantía",
                "observaciones": "Comparativo revisado por Dirección",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        adjudicacion = AdjudicacionCompra.objects.get(presentacion=presentacion)
        self.assertEqual(adjudicacion.estado, AdjudicacionCompra.Estado.AUTORIZADA)
        self.assertEqual(adjudicacion.ganadores.get().candidato_id, ganador_caro.pk)
        self.assertIn("mejor garantía", adjudicacion.ganadores.get().justificacion)
        self.assertEqual(adjudicacion.ganadores.get().cantidad, Decimal("6"))
        pagina = self.client.get(reverse("direccion:presentacion_candidatos_detalle", args=[presentacion.pk]))
        self.assertContains(pagina, "Comparativo para decisión de Dirección")
        self.assertContains(pagina, "Adjudicado por Dirección")

    def test_presentacion_de_una_opcion_aconseja_devolver_a_compras(self):
        oferta = self._oferta()
        guardar_candidato(
            solicitud_id=self.solicitud.pk, oferta_id=oferta.pk,
            usuario=self.compras, justificacion="Única oferta cotizada",
        )
        presentacion, _ = presentar_candidatos(
            solicitud_id=self.solicitud.pk, usuario=self.compras,
            observaciones="Comparativo incompleto", clave_idempotencia=uuid.uuid4(),
        )
        self.client.force_login(self.direccion)
        pagina = self.client.get(reverse("direccion:presentacion_candidatos_detalle", args=[presentacion.pk]))
        self.assertContains(pagina, "Solo se presentó un candidato")
        self.assertContains(pagina, "Devolver comparativo")

    def test_direccion_adjudica_solo_un_candidato_y_cantidad_autorizada(self):
        presentacion, candidatos = self._presentacion_con_dos_candidatos()
        clave_borrador = uuid.uuid4()
        adjudicacion, creada = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{
                "candidato_id": candidatos[1].pk,
                "justificacion": "Mejores condiciones comerciales",
            }],
            observaciones="Ganador revisado", clave_idempotencia=clave_borrador,
        )
        repetida, creada_repetida = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{
                "candidato_id": candidatos[1].pk,
                "justificacion": "Mejores condiciones comerciales",
            }],
            observaciones="Ganador revisado", clave_idempotencia=clave_borrador,
        )
        self.assertTrue(creada)
        self.assertFalse(creada_repetida)
        self.assertEqual(repetida.pk, adjudicacion.pk)
        ganador = adjudicacion.ganadores.get()
        self.assertEqual(ganador.candidato, candidatos[1])
        self.assertEqual(ganador.cantidad, Decimal("6"))

        clave = uuid.uuid4()
        autorizada, creada = autorizar_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
            observaciones="Gasto autorizado", clave_idempotencia=clave,
        )
        repetida, creada_repetida = autorizar_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
            observaciones="Gasto autorizado", clave_idempotencia=clave,
        )
        self.assertTrue(creada)
        self.assertFalse(creada_repetida)
        self.assertEqual(repetida.pk, autorizada.pk)
        self.assertEqual(autorizada.estado, AdjudicacionCompra.Estado.AUTORIZADA)
        self.assertEqual(autorizada.totales_por_moneda, {"MXN": "696.00"})
        self.assertTrue(autorizada.huella_snapshot)

    def test_no_adjudica_oferta_no_presentada_ni_cambia_cantidad(self):
        presentacion, candidatos = self._presentacion_con_dos_candidatos()
        no_presentada = self._oferta(proveedor=self.proveedores[0])
        candidato_extra = CandidatoOfertaCompra.objects.create(
            comparativo=presentacion.comparativo,
            validacion_alcance=self.alcance,
            partida_solicitud=self.partida_1,
            oferta=no_presentada,
            justificacion="Creado después del snapshot",
            propuesto_por=self.compras,
        )
        with self.assertRaisesMessage(ValidationError, "presentación vigente"):
            guardar_adjudicacion(
                presentacion_id=presentacion.pk, usuario=self.direccion,
                decisiones=[{"candidato_id": candidato_extra.pk, "justificacion": "No válido"}],
                observaciones="", clave_idempotencia=uuid.uuid4(),
            )
        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{"candidato_id": candidatos[0].pk, "justificacion": "Ganador"}],
            observaciones="", clave_idempotencia=uuid.uuid4(),
        )
        AdjudicacionOfertaCompra.objects.filter(adjudicacion=adjudicacion).update(
            cantidad=Decimal("5"),
        )
        with self.assertRaisesMessage(ValidationError, "alcance autorizado"):
            autorizar_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
                observaciones="", clave_idempotencia=uuid.uuid4(),
            )

    def test_alcance_v1_no_admite_adjudicacion_delegada(self):
        presentacion, candidatos = self._presentacion_con_dos_candidatos()
        with self.assertRaises(PermissionDenied):
            guardar_adjudicacion(
                presentacion_id=presentacion.pk, usuario=self.consulta,
                decisiones=[{"candidato_id": candidatos[0].pk, "justificacion": "Intento"}],
                observaciones="", clave_idempotencia=uuid.uuid4(),
            )
        modulo_compras = ModuloSistema.objects.get(clave="COMPRAS")
        PermisoUsuarioModulo.objects.update_or_create(
            perfil=self.consulta.perfil_sistema, modulo=modulo_compras,
            defaults={"puede_ver": True, "puede_autorizar": True},
        )
        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{"candidato_id": candidatos[0].pk, "justificacion": "Ganador"}],
            observaciones="", clave_idempotencia=uuid.uuid4(),
        )
        with self.assertRaisesMessage(ValidationError, "no admite delegación"):
            delegar_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
                delegado=self.consulta, alcance="Decidir únicamente esta operación",
            )
        # Incluso un registro histórico o creado administrativamente no habilita
        # la decisión de ALCANCE_V1 sin DIRECCION/autorizar.
        DelegacionAdjudicacionCompra.objects.create(
            adjudicacion=adjudicacion, delegante=self.direccion,
            delegado=self.consulta, alcance="Delegación histórica",
        )
        with self.assertRaises(PermissionDenied):
            autorizar_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=self.consulta,
                observaciones="Intento delegado", clave_idempotencia=uuid.uuid4(),
            )
        autorizada, _ = autorizar_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
            observaciones="Decisión directa de Dirección", clave_idempotencia=uuid.uuid4(),
        )
        self.assertEqual(autorizada.autorizada_por, self.direccion)

    def test_compras_presenta_y_consulta_pero_no_declara_ganadores(self):
        presentacion, candidatos = self._presentacion_con_dos_candidatos()
        modulo_compras = ModuloSistema.objects.get(clave="COMPRAS")
        permiso = PermisoUsuarioModulo.objects.get(
            perfil=self.compras.perfil_sistema, modulo=modulo_compras,
        )
        permiso.puede_autorizar = True
        permiso.save(update_fields=["puede_autorizar"])
        with self.assertRaises(PermissionDenied):
            guardar_adjudicacion(
                presentacion_id=presentacion.pk, usuario=self.compras,
                decisiones=[{"candidato_id": candidatos[0].pk, "justificacion": "Intento"}],
                observaciones="", clave_idempotencia=uuid.uuid4(),
            )
        self.client.force_login(self.compras)
        respuesta = self.client.post(
            reverse("direccion:presentacion_candidatos_adjudicar", args=[presentacion.pk]),
            {
                "clave_idempotencia": uuid.uuid4(), "accion": "AUTORIZAR",
                f"ganador_{self.partida_1.pk}": candidatos[0].pk,
                f"justificacion_candidato_{candidatos[0].pk}": "Intento",
            },
        )
        self.assertEqual(respuesta.status_code, 403)

        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{"candidato_id": candidatos[0].pk, "justificacion": "Ganador"}],
            observaciones="", clave_idempotencia=uuid.uuid4(),
        )
        autorizar_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
            observaciones="Autorizada", clave_idempotencia=uuid.uuid4(),
        )
        consulta = self.client.get(
            reverse("compras:adjudicacion_detalle", args=[adjudicacion.pk])
        )
        self.assertEqual(consulta.status_code, 200)
        self.assertContains(consulta, "Resultado de Dirección")

    def test_post_no_autorizado_no_crea_adjudicacion(self):
        presentacion, candidatos = self._presentacion_con_dos_candidatos()
        self.client.force_login(self.consulta)
        respuesta = self.client.post(
            reverse("direccion:presentacion_candidatos_adjudicar", args=[presentacion.pk]),
            {
                "clave_idempotencia": uuid.uuid4(), "accion": "AUTORIZAR",
                f"ganador_{self.partida_1.pk}": candidatos[0].pk,
                f"justificacion_candidato_{candidatos[0].pk}": "Intento",
            },
        )
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(AdjudicacionCompra.objects.exists())

    def test_rechazo_es_justificado_idempotente_y_notifica_compras(self):
        presentacion, candidatos = self._presentacion_con_dos_candidatos()
        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{"candidato_id": candidatos[0].pk, "justificacion": "Opción revisada"}],
            observaciones="", clave_idempotencia=uuid.uuid4(),
        )
        clave = uuid.uuid4()
        rechazada, creada = rechazar_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
            motivo="Condiciones no convenientes", clave_idempotencia=clave,
        )
        repetida, creada_repetida = rechazar_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
            motivo="Condiciones no convenientes", clave_idempotencia=clave,
        )
        self.assertTrue(creada)
        self.assertFalse(creada_repetida)
        self.assertEqual(repetida.pk, rechazada.pk)
        presentacion.refresh_from_db()
        self.assertEqual(rechazada.estado, AdjudicacionCompra.Estado.RECHAZADA)
        self.assertEqual(presentacion.estado, PresentacionCandidatosCompra.Estado.RECHAZADA)

    def _escenario_multiproducto(self):
        solicitud = SolicitudCompra.objects.create(
            origen=SolicitudCompra.Origen.REABASTECIMIENTO,
            flujo_comercial_version=SolicitudCompra.FlujoComercial.ALCANCE_V1,
            estado=SolicitudCompra.Estado.REVISADA, almacen_solicitante=self.almacen,
            motivo="Dos partidas", solicitada_por=self.compras,
        )
        partidas = [
            PartidaSolicitudCompra.objects.create(
                solicitud=solicitud, producto=self.producto, unidad=self.unidad,
                descripcion_snapshot=f"Material {orden}", unidad_snapshot="PZA-CAN",
                cantidad_solicitada=Decimal(cantidad), estado_revision="PROCEDE", orden=orden,
            )
            for orden, cantidad in ((1, "2"), (2, "3"))
        ]
        alcance, _ = solicitar_validacion_alcance(
            solicitud_id=solicitud.pk, usuario=self.compras,
            justificacion="Autorizar ambos", clave_idempotencia=uuid.uuid4(),
        )
        decidir_validacion_alcance(
            validacion_id=alcance.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Ambas partidas",
            clave_idempotencia=uuid.uuid4(),
            decisiones=[{
                "partida_id": partida.pk, "cantidad_autorizada": str(partida.cantidad_solicitada),
                "tratamiento_exclusion": "", "justificacion": "",
            } for partida in partidas],
        )
        cotizacion = CotizacionProveedor.objects.create(
            solicitud=solicitud, proveedor=self.proveedores[0],
            modalidad=CotizacionProveedor.Modalidad.EN_LINEA, moneda="MXN",
            tratamiento_iva=CotizacionProveedor.TratamientoIVA.ADICIONAL,
            tasa_iva=Decimal("16"), costo_envio=Decimal("20"),
            tratamiento_iva_envio=CotizacionProveedor.TratamientoIVACosto.NO_APLICA,
            tratamiento_iva_otros=CotizacionProveedor.TratamientoIVACosto.NO_APLICA,
            costos_adicionales_confirmados=True, capturada_por=self.compras,
            vigencia_hasta=timezone.localdate() + timedelta(days=30),
        )
        ofertas = [
            PartidaCotizacionProveedor.objects.create(
                cotizacion=cotizacion, partida_solicitud=partida,
                cantidad_ofertada=partida.cantidad_solicitada,
                precio_unitario=precio, descripcion_ofertada=partida.descripcion_snapshot,
            )
            for partida, precio in zip(partidas, (Decimal("100"), Decimal("50")))
        ]
        candidatos = [
            guardar_candidato(
                solicitud_id=solicitud.pk, oferta_id=oferta.pk,
                usuario=self.compras, justificacion="Oferta multiproducto",
            )[0] for oferta in ofertas
        ]
        presentacion, _ = presentar_candidatos(
            solicitud_id=solicitud.pk, usuario=self.compras,
            observaciones="Propuesta completa", clave_idempotencia=uuid.uuid4(),
        )
        return solicitud, partidas, presentacion, candidatos

    def test_multiproducto_completo_contabiliza_costos_globales_una_vez(self):
        _, _, presentacion, candidatos = self._escenario_multiproducto()
        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{
                "candidato_id": candidato.pk, "justificacion": "Ganador por partida",
            } for candidato in candidatos],
            observaciones="Propuesta completa", clave_idempotencia=uuid.uuid4(),
        )
        autorizar_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
            observaciones="Autorizada", clave_idempotencia=uuid.uuid4(),
        )
        adjudicacion.refresh_from_db()
        self.assertEqual(adjudicacion.totales_por_moneda, {"MXN": "426.00"})
        self.assertEqual(len(adjudicacion.snapshot_economico["propuestas"]), 1)

    def test_multiproducto_parcial_con_envio_global_se_bloquea(self):
        solicitud, partidas, presentacion, candidatos = self._escenario_multiproducto()
        otra = CotizacionProveedor.objects.create(
            solicitud=solicitud, proveedor=self.proveedores[1],
            modalidad=CotizacionProveedor.Modalidad.EN_LINEA, moneda="MXN",
            tratamiento_iva=CotizacionProveedor.TratamientoIVA.ADICIONAL,
            tasa_iva=Decimal("16"),
            tratamiento_iva_envio=CotizacionProveedor.TratamientoIVACosto.NO_APLICA,
            tratamiento_iva_otros=CotizacionProveedor.TratamientoIVACosto.NO_APLICA,
            costos_adicionales_confirmados=True, capturada_por=self.compras,
        )
        oferta_otra = PartidaCotizacionProveedor.objects.create(
            cotizacion=otra, partida_solicitud=partidas[1], cantidad_ofertada=Decimal("3"),
            precio_unitario=Decimal("55"), descripcion_ofertada="Oferta separada",
        )
        # La oferta agregada después de la presentación no puede usarse; se crea
        # una nueva versión presentada para probar la combinación parcial real.
        devolver_presentacion_candidatos(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            motivo="Agregar otra opción", clave_idempotencia=uuid.uuid4(),
        )
        candidato_otra, _ = guardar_candidato(
            solicitud_id=solicitud.pk, oferta_id=oferta_otra.pk,
            usuario=self.compras, justificacion="Opción separada",
        )
        presentacion, _ = presentar_candidatos(
            solicitud_id=solicitud.pk, usuario=self.compras,
            observaciones="Nueva combinación", clave_idempotencia=uuid.uuid4(),
        )
        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[
                {"candidato_id": candidatos[0].pk, "justificacion": "Primera"},
                {"candidato_id": candidato_otra.pk, "justificacion": "Segunda"},
            ], observaciones="Combinación", clave_idempotencia=uuid.uuid4(),
        )
        with self.assertRaisesMessage(ValidationError, "costos globales"):
            autorizar_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
                observaciones="", clave_idempotencia=uuid.uuid4(),
            )



    # INC 4 (ALCANCE_V1): las órdenes nacen exclusivamente de los ganadores.
    def _adjudicacion_para_orden(self):
        presentacion, candidatos = self._presentacion_con_dos_candidatos()
        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{"candidato_id": candidatos[0].pk,
                         "justificacion": "Proveedor ganador"}],
            observaciones="Decisión de Dirección", clave_idempotencia=uuid.uuid4(),
        )
        autorizar_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
            observaciones="Gasto aprobado", clave_idempotencia=uuid.uuid4(),
        )
        adjudicacion.refresh_from_db()
        return adjudicacion

    def test_inc4_orden_con_ganador_autorizado_conserva_total_y_alcance(self):
        adjudicacion = self._adjudicacion_para_orden()
        ordenes, creadas = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(),
        )
        self.assertTrue(creadas)
        self.assertEqual(len(ordenes), 1)
        orden = ordenes[0]
        self.assertIsNone(orden.autorizacion_id)
        self.assertEqual(orden.adjudicacion_id, adjudicacion.pk)
        self.assertEqual(orden.proveedor_id, adjudicacion.ganadores.get().proveedor_id)
        self.assertEqual(orden.moneda, 'MXN')
        self.assertEqual(orden.total_autorizado, Decimal('696.00'))
        self.assertEqual(orden.snapshot_autorizado['huella_adjudicacion'], adjudicacion.huella_snapshot)
        partida = orden.partidas.get()
        self.assertEqual(partida.cantidad, Decimal('6'))
        self.assertEqual(partida.precio_unitario, Decimal('100'))
        self.assertEqual(partida.subtotal, Decimal('600.00'))
        self.assertEqual(partida.destino_snapshot, [])
        self.assertEqual(self.partida_1.cantidad_solicitada, Decimal('10'))

    def test_inc4_reintentos_no_duplican_ordenes_ni_historial(self):
        adjudicacion = self._adjudicacion_para_orden()
        clave = uuid.uuid4()
        primera, _ = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=clave,
        )
        repetidas, creada = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=clave,
        )
        otras, otra_creada = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(),
        )
        self.assertFalse(creada)
        self.assertFalse(otra_creada)
        self.assertEqual(primera[0].pk, repetidas[0].pk)
        self.assertEqual(primera[0].pk, otras[0].pk)
        self.assertEqual(OrdenCompra.objects.filter(adjudicacion=adjudicacion).count(), 1)
        self.assertEqual(HistorialAdquisicionCompra.objects.filter(
            orden=primera[0], accion='ORDEN_CREADA',
        ).count(), 1)

    def test_inc4_no_emite_sin_autorizacion_economica(self):
        presentacion, candidatos = self._presentacion_con_dos_candidatos()
        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{"candidato_id": candidatos[0].pk, "justificacion": "Elegido"}],
            observaciones='', clave_idempotencia=uuid.uuid4(),
        )
        with self.assertRaisesMessage(ValidationError, 'todavía no ha autorizado'):
            crear_ordenes_desde_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=self.compras,
                clave_idempotencia=uuid.uuid4(),
            )
        self.assertFalse(OrdenCompra.objects.exists())

    def test_inc4_usuario_no_autorizado_recibe_403_y_no_crea_orden(self):
        adjudicacion = self._adjudicacion_para_orden()
        with self.assertRaises(PermissionDenied):
            crear_ordenes_desde_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
                clave_idempotencia=uuid.uuid4(),
            )
        self.client.force_login(self.consulta)
        respuesta = self.client.post(
            reverse('compras:crear_ordenes_adjudicacion', args=[adjudicacion.pk]),
            {"clave_idempotencia": str(uuid.uuid4())},
        )
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(OrdenCompra.objects.exists())

    def test_inc4_un_destino_recibe_solo_cantidad_reducida(self):
        destino = DestinoSolicitudCompra.objects.create(
            partida=self.partida_1, tipo=DestinoSolicitudCompra.Tipo.STOCK,
            almacen_destino=self.almacen, cantidad_asignada=Decimal('10'),
        )
        adjudicacion = self._adjudicacion_para_orden()
        orden = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(),
        )[0][0]
        partida = orden.partidas.get()
        self.assertEqual(Decimal(partida.destino_snapshot[0]['cantidad']), Decimal('6'))
        self.assertEqual(Decimal(partida.destino_snapshot[0]['cantidad_origen']), Decimal('10'))
        self.assertEqual(_destino_snapshot(partida, destino), Decimal('6'))
        destino.cantidad_asignada = Decimal('9')
        destino.save(update_fields=['cantidad_asignada'])
        with self.assertRaises(ValidationError):
            _destino_snapshot(partida, destino)

    def test_inc4_varios_destinos_reducidos_exigen_distribucion_explicita(self):
        segundo_almacen = AlmacenFisico.objects.create(empresa='GDS', nombre='Almacén secundario inc4')
        uno = DestinoSolicitudCompra.objects.create(
            partida=self.partida_1, tipo=DestinoSolicitudCompra.Tipo.STOCK,
            almacen_destino=self.almacen, cantidad_asignada=Decimal('5'),
        )
        dos = DestinoSolicitudCompra.objects.create(
            partida=self.partida_1, tipo=DestinoSolicitudCompra.Tipo.STOCK,
            almacen_destino=segundo_almacen, cantidad_asignada=Decimal('5'),
        )
        adjudicacion = self._adjudicacion_para_orden()
        with self.assertRaisesMessage(ValidationError, 'varios destinos'):
            crear_ordenes_desde_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=self.compras,
                clave_idempotencia=uuid.uuid4(),
            )
        mala = {str(self.partida_1.pk): {str(uno.pk): '5', str(dos.pk): '2'}}
        with self.assertRaisesMessage(ValidationError, 'sumar exactamente'):
            crear_ordenes_desde_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=self.compras,
                clave_idempotencia=uuid.uuid4(), distribucion_destinos=mala,
            )
        distribucion = {str(self.partida_1.pk): {str(uno.pk): '3', str(dos.pk): '3'}}
        orden = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(), distribucion_destinos=distribucion,
        )[0][0]
        partida = orden.partidas.get()
        self.assertEqual(sum(Decimal(d['cantidad']) for d in partida.destino_snapshot), Decimal('6'))
        self.assertEqual(_destino_snapshot(partida, uno), Decimal('3'))
        self.assertEqual(_destino_snapshot(partida, dos), Decimal('3'))
        with self.assertRaisesMessage(ValidationError, 'contenido diferente'):
            crear_ordenes_desde_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=self.compras,
                clave_idempotencia=uuid.uuid4(),
                distribucion_destinos={str(self.partida_1.pk): {str(uno.pk): '2', str(dos.pk): '4'}},
            )

    def test_inc4_multiproducto_global_contabilizado_una_vez(self):
        _, _, presentacion, candidatos = self._escenario_multiproducto()
        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{"candidato_id": candidato.pk, "justificacion": "Ganador"}
                        for candidato in candidatos],
            observaciones='', clave_idempotencia=uuid.uuid4(),
        )
        autorizar_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
            observaciones='', clave_idempotencia=uuid.uuid4(),
        )
        ordenes, _ = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(),
        )
        self.assertEqual(len(ordenes), 1)
        self.assertEqual(ordenes[0].partidas.count(), 2)
        self.assertEqual(ordenes[0].total_autorizado, Decimal('426.00'))

    def test_inc4_solicitud_pago_nueva_exige_permiso_enviar(self):
        # INC 5 reemplaza el bloqueo temporal anterior: solo Compras/enviar puede solicitar.
        adjudicacion = self._adjudicacion_para_orden()
        orden = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(),
        )[0][0]
        with self.assertRaises(PermissionDenied):
            solicitar_pago(
                orden_id=orden.pk, usuario=self.compras, importe=Decimal('100'),
                clave_idempotencia=uuid.uuid4(),
            )
        self.assertEqual(orden.solicitudes_pago.count(), 0)

    def test_inc4_navegacion_y_creacion_http_de_orden(self):
        adjudicacion = self._adjudicacion_para_orden()
        self.client.force_login(self.compras)
        url = reverse('compras:adjudicacion_detalle', args=[adjudicacion.pk])
        self.assertContains(self.client.get(url), 'Generar órdenes desde adjudicación autorizada')
        respuesta = self.client.post(
            reverse('compras:crear_ordenes_adjudicacion', args=[adjudicacion.pk]),
            {"clave_idempotencia": str(uuid.uuid4())},
        )
        self.assertEqual(respuesta.status_code, 302)
        orden = OrdenCompra.objects.get(adjudicacion=adjudicacion)
        self.assertContains(self.client.get(reverse('compras:orden_detalle', args=[orden.pk])),
                            'Adjudicación de Dirección')
        self.assertContains(self.client.get(reverse('compras:ordenes')), orden.folio)

    def test_inc4_ganadores_distintos_generan_ordenes_separadas_por_moneda(self):
        solicitud = SolicitudCompra.objects.create(
            origen=SolicitudCompra.Origen.REABASTECIMIENTO,
            flujo_comercial_version=SolicitudCompra.FlujoComercial.ALCANCE_V1,
            estado=SolicitudCompra.Estado.REVISADA,
            almacen_solicitante=self.almacen,
            motivo='Dos proveedores con monedas distintas', solicitada_por=self.compras,
        )
        partidas = [
            PartidaSolicitudCompra.objects.create(
                solicitud=solicitud, producto=self.producto, unidad=self.unidad,
                descripcion_snapshot=f'Material {indice}', unidad_snapshot='PZA-CAN',
                cantidad_solicitada=Decimal(cantidad), estado_revision='PROCEDE', orden=indice,
            ) for indice, cantidad in ((1, '2'), (2, '3'))
        ]
        validacion, _ = solicitar_validacion_alcance(
            solicitud_id=solicitud.pk, usuario=self.compras,
            justificacion='Autorización completa', clave_idempotencia=uuid.uuid4(),
        )
        decidir_validacion_alcance(
            validacion_id=validacion.pk, usuario=self.direccion,
            decision='AUTORIZAR', observaciones='', clave_idempotencia=uuid.uuid4(),
            decisiones=[
                {'partida_id': p.pk, 'cantidad_autorizada': str(p.cantidad_solicitada),
                 'tratamiento_exclusion': '', 'justificacion': 'Necesaria'}
                for p in partidas
            ],
        )
        candidatos = []
        for indice, (partida, proveedor, moneda) in enumerate(zip(
            partidas, self.proveedores, ('MXN', 'USD')
        ), 1):
            cotizacion = CotizacionProveedor.objects.create(
                solicitud=solicitud, proveedor=proveedor,
                modalidad=CotizacionProveedor.Modalidad.EN_LINEA, moneda=moneda,
                tratamiento_iva=CotizacionProveedor.TratamientoIVA.ADICIONAL,
                tasa_iva=Decimal('16'),
                tratamiento_iva_envio=CotizacionProveedor.TratamientoIVACosto.NO_APLICA,
                tratamiento_iva_otros=CotizacionProveedor.TratamientoIVACosto.NO_APLICA,
                costos_adicionales_confirmados=True, capturada_por=self.compras,
            )
            oferta = PartidaCotizacionProveedor.objects.create(
                cotizacion=cotizacion, partida_solicitud=partida,
                cantidad_ofertada=partida.cantidad_solicitada,
                precio_unitario=Decimal('100'), descripcion_ofertada=f'Cotizada {indice}',
            )
            candidato, _ = guardar_candidato(
                solicitud_id=solicitud.pk, oferta_id=oferta.pk,
                usuario=self.compras, justificacion='Opción elegible',
            )
            candidatos.append(candidato)
        presentacion, _ = presentar_candidatos(
            solicitud_id=solicitud.pk, usuario=self.compras,
            observaciones='Opciones en monedas separadas', clave_idempotencia=uuid.uuid4(),
        )
        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=presentacion.pk, usuario=self.direccion,
            decisiones=[{'candidato_id': c.pk, 'justificacion': 'Proveedor ganador'} for c in candidatos],
            observaciones='', clave_idempotencia=uuid.uuid4(),
        )
        autorizar_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.direccion,
            observaciones='', clave_idempotencia=uuid.uuid4(),
        )
        clave = uuid.uuid4()
        ordenes, creada = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=clave,
        )
        self.assertTrue(creada)
        self.assertEqual(len(ordenes), 2)
        otra_adjudicacion = self._adjudicacion_para_orden()
        with self.assertRaisesMessage(ValidationError, 'clave de reintento'):
            crear_ordenes_desde_adjudicacion(
                adjudicacion_id=otra_adjudicacion.pk, usuario=self.compras,
                clave_idempotencia=clave,
            )
        self.assertEqual(
            {o.moneda: o.total_autorizado for o in ordenes},
            {'MXN': Decimal('232.00'), 'USD': Decimal('348.00')},
        )
        self.assertEqual({o.proveedor_id for o in ordenes}, {p.pk for p in self.proveedores})
        self.assertTrue(all(o.partidas.count() == 1 for o in ordenes))


    # INC 5: solicitud nueva sin datos bancarios, pago externo y compatibilidad histórica.
    def _orden_pagable(self):
        permiso = self.compras.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="COMPRAS")
        permiso.puede_enviar = True
        permiso.save(update_fields=["puede_enviar"])
        adjudicacion = self._adjudicacion_para_orden()
        return crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(),
        )[0][0]

    def _pago_directivo_habilitado(self):
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_registrar_pago = True
        permiso.save(update_fields=["puede_registrar_pago"])

    def test_inc5_nueva_orden_muestra_solicitud_sin_campos_bancarios(self):
        orden = self._orden_pagable()
        self.client.force_login(self.compras)
        respuesta = self.client.get(reverse("compras:orden_detalle", args=[orden.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Preparar nueva solicitud de pago")
        self.assertNotContains(respuesta, 'name="beneficiario"')
        self.assertNotContains(respuesta, 'name="datos_bancarios_enmascarados"')
        self.assertContains(respuesta, "Documento de soporte")

    def test_inc5_pedido_pago_post_no_acepta_datos_bancarios_forged(self):
        orden = self._orden_pagable()
        self.client.force_login(self.compras)
        respuesta = self.client.post(reverse("compras:solicitar_pago", args=[orden.pk]), {
            "clave_idempotencia": str(uuid.uuid4()), "importe": "100.00",
            "beneficiario": "Beneficiario inyectado", "datos_bancarios_enmascarados": "CLABE inyectada",
            "concepto": "Orden adjudicada", "observaciones": "Pago externo", "vencimiento": "",
        })
        self.assertEqual(respuesta.status_code, 302)
        solicitud = orden.solicitudes_pago.get()
        self.assertEqual(solicitud.beneficiario, orden.proveedor.nombre)
        self.assertEqual(solicitud.datos_bancarios_enmascarados, "")
        self.assertEqual(solicitud.concepto_transferencia, "Orden adjudicada")
        self.assertEqual(solicitud.moneda, orden.moneda)

    def test_inc5_compra_sin_permiso_enviar_no_solicita_pago_por_post(self):
        adjudicacion = self._adjudicacion_para_orden()
        orden = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(),
        )[0][0]
        self.client.force_login(self.compras)
        respuesta = self.client.post(reverse("compras:solicitar_pago", args=[orden.pk]), {
            "clave_idempotencia": str(uuid.uuid4()), "importe": "100.00",
        })
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(orden.solicitudes_pago.exists())

    def test_inc5_solicitar_pago_es_idempotente_y_rechaza_conflicto(self):
        orden = self._orden_pagable()
        clave = uuid.uuid4()
        uno, creado = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("100"),
            concepto="Pago autorizado", clave_idempotencia=clave,
        )
        repetida, duplicada = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("100"),
            concepto="Pago autorizado", clave_idempotencia=clave,
        )
        self.assertTrue(creado)
        self.assertFalse(duplicada)
        self.assertEqual(uno.pk, repetida.pk)
        with self.assertRaisesMessage(ValidationError, "clave de reintento"):
            solicitar_pago(
                orden_id=orden.pk, usuario=self.compras, importe=Decimal("101"),
                concepto="Pago autorizado", clave_idempotencia=clave,
            )
        self.assertEqual(orden.solicitudes_pago.count(), 1)

    def test_inc5_solicitudes_no_exceden_el_total_autorizado(self):
        orden = self._orden_pagable()
        solicitar_pago(orden_id=orden.pk, usuario=self.compras,
                       importe=Decimal("300"), clave_idempotencia=uuid.uuid4())
        with self.assertRaisesMessage(ValidationError, "exceden"):
            solicitar_pago(orden_id=orden.pk, usuario=self.compras,
                           importe=Decimal("400"), clave_idempotencia=uuid.uuid4())
        self.assertEqual(orden.solicitudes_pago.count(), 1)

    def test_inc5_direccion_registra_pago_repetido_sin_duplicar(self):
        orden = self._orden_pagable()
        solicitud, _ = solicitar_pago(orden_id=orden.pk, usuario=self.compras,
                                      importe=Decimal("100"), clave_idempotencia=uuid.uuid4())
        self._pago_directivo_habilitado()
        clave = uuid.uuid4()
        fecha = timezone.now()
        def parametros(referencia="REFERENCIA-1"):
            return {
                "solicitud_id": solicitud.pk, "usuario": self.direccion,
                "estado": PagoExternoCompra.Estado.REPORTADO,
                "importe": Decimal("100"), "fecha_pago": fecha,
                "referencia": referencia,
                "comprobante": SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
                "clave_idempotencia": clave,
            }
        pago, creado = registrar_pago_externo(**parametros())
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, SolicitudPagoCompra.Estado.PAGADA)
        repetido, creado_repetido = registrar_pago_externo(**parametros())
        self.assertTrue(creado)
        self.assertFalse(creado_repetido)
        self.assertEqual(pago.pk, repetido.pk)
        self.assertEqual(solicitud.pagos_reportados.count(), 1)
        with self.assertRaisesMessage(ValidationError, "clave de reintento"):
            registrar_pago_externo(**parametros(referencia="OTRA-REFERENCIA"))
        self.assertEqual(solicitud.pagos_reportados.count(), 1)

    def test_inc5_direccion_sin_permiso_pago_no_puede_registrar(self):
        orden = self._orden_pagable()
        solicitud, _ = solicitar_pago(orden_id=orden.pk, usuario=self.compras,
                                      importe=Decimal("100"), clave_idempotencia=uuid.uuid4())
        self.client.force_login(self.direccion)
        respuesta = self.client.post(reverse("direccion:registrar_pago_compra", args=[solicitud.pk]), {
            "clave_idempotencia": str(uuid.uuid4()), "estado": "REPORTADO",
            "importe": "100.00", "fecha_pago": timezone.now().strftime("%Y-%m-%dT%H:%M"),
            "referencia": "SIN-PERMISO", "comprobante": SimpleUploadedFile("c.pdf", b"%PDF-1.4\n%%EOF"),
        })
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(solicitud.pagos_reportados.exists())

    def test_inc5_direccion_consulta_la_orden_nueva_sin_campos_bancarios(self):
        orden = self._orden_pagable()
        solicitud, _ = solicitar_pago(orden_id=orden.pk, usuario=self.compras,
                                      importe=Decimal("100"), clave_idempotencia=uuid.uuid4())
        self.client.force_login(self.direccion)
        detalle = self.client.get(reverse("direccion:solicitud_pago_compra_detalle", args=[solicitud.pk]))
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(detalle, "Adjudicación autorizada")
        self.assertNotContains(detalle, "Datos enmascarados")
        self.assertNotContains(detalle, "Beneficiario")
        bandeja = self.client.get(reverse("direccion:solicitudes_pago_compras"))
        self.assertEqual(bandeja.status_code, 200)
        self.assertContains(bandeja, orden.folio)

    def test_inc5_pago_reportado_no_confirma_automaticamente_proveedor(self):
        orden = self._orden_pagable()
        solicitud, _ = solicitar_pago(orden_id=orden.pk, usuario=self.compras,
                                      importe=Decimal("100"), clave_idempotencia=uuid.uuid4())
        self._pago_directivo_habilitado()
        registrar_pago_externo(
            solicitud_id=solicitud.pk, usuario=self.direccion,
            estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("100"),
            fecha_pago=timezone.now(), referencia="OPERACION-EXTERNA",
            comprobante=SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
            clave_idempotencia=uuid.uuid4(),
        )
        orden.refresh_from_db()
        self.assertEqual(orden.estado, OrdenCompra.Estado.PAGO_REPORTADO)
        self.assertFalse(hasattr(orden, "confirmacion_proveedor"))
        confirmacion = confirmar_proveedor(
            orden_id=orden.pk, usuario=self.compras,
            pago_reconocido=True, pedido_confirmado=True,
            numero_pedido="PEDIDO-EXTERNO",
        )
        self.assertTrue(confirmacion.pedido_confirmado)
        # hasattr() consultó la relación cuando no existía y Django almacenó
        # ese resultado en la caché de esta instancia de orden.
        # Releer de BD también verifica que se persistió la confirmación.
        orden_actualizada = OrdenCompra.objects.get(pk=orden.pk)
        self.assertTrue(orden_actualizada.confirmacion_proveedor.pedido_confirmado)
        self.assertEqual(orden_actualizada.estado, OrdenCompra.Estado.PEDIDO_CONFIRMADO)


    def test_inc5_registrar_pago_sin_direccion_ver_accede_bandeja_y_detalle(self):
        orden = self._orden_pagable()
        solicitud, _ = solicitar_pago(orden_id=orden.pk, usuario=self.compras,
                                      importe=Decimal("100"), clave_idempotencia=uuid.uuid4())
        User = get_user_model()
        responsable = User.objects.create_user("solo-pagos-inc5", password="test")
        perfil = PerfilUsuarioSistema.objects.create(usuario=responsable, activo=True)
        modulo = ModuloSistema.objects.get(clave="DIRECCION")
        PermisoUsuarioModulo.objects.create(
            perfil=perfil, modulo=modulo,
            puede_ver=False, puede_registrar_pago=True,
        )
        self.client.force_login(responsable)
        self.assertEqual(self.client.get(reverse("direccion:solicitudes_pago_compras")).status_code, 200)
        self.assertEqual(self.client.get(reverse(
            "direccion:solicitud_pago_compra_detalle", args=[solicitud.pk],
        )).status_code, 200)


    def test_inc5_registro_http_pago_externo_autorizado(self):
        orden = self._orden_pagable()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras,
            importe=Decimal("100"), clave_idempotencia=uuid.uuid4(),
        )
        self._pago_directivo_habilitado()
        self.client.force_login(self.direccion)
        respuesta = self.client.post(reverse("direccion:registrar_pago_compra", args=[solicitud.pk]), {
            "clave_idempotencia": str(uuid.uuid4()), "estado": "REPORTADO",
            "importe": "100.00", "fecha_pago": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            "referencia": "OPERACION-FLUJO-NUEVO",
            "comprobante": SimpleUploadedFile(
                "transferencia.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf",
            ),
        })
        self.assertEqual(respuesta.status_code, 302)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, SolicitudPagoCompra.Estado.PAGADA)
        self.assertEqual(solicitud.pagos_reportados.count(), 1)
        orden.refresh_from_db()
        self.assertEqual(orden.estado, OrdenCompra.Estado.PAGO_REPORTADO)
