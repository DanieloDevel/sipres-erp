import uuid
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from django.urls import reverse

from apps.almacen.models import MovimientoInventarioAlmacen
from apps.sistema.models import ModuloSistema, PermisoRolModulo, RolSistema
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from .models import (
    ConfirmacionProveedorCompra, EnvioOrdenCompra, HistorialAdquisicionCompra, OrdenCompra,
    PagoExternoCompra, SolicitudPagoCompra,
)
from .services.adquisiciones import (
    confirmar_proveedor, crear_ordenes_desde_autorizacion, devolver_solicitud_pago,
    registrar_envio, registrar_pago_externo, reportar_entrega_envio, solicitar_pago,
)
from .services.autorizaciones import decidir_autorizacion
from .test_incremento3 import ComprasIncrementoTresTests


class ComprasIncrementoCuatroTests(ComprasIncrementoTresTests):
    def autorizacion_aprobada(self):
        autorizacion = self.enviar()
        decidir_autorizacion(
            autorizacion_id=autorizacion.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Aprobada para pruebas aisladas",
        )
        autorizacion.refresh_from_db()
        return autorizacion

    def crear_orden(self):
        autorizacion = self.autorizacion_aprobada()
        return crear_ordenes_desde_autorizacion(
            autorizacion_id=autorizacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(),
        )[0][0]

    def test_orden_exige_autorizacion_y_es_idempotente(self):
        pendiente = self.enviar()
        with self.assertRaises(ValidationError):
            crear_ordenes_desde_autorizacion(
                autorizacion_id=pendiente.pk, usuario=self.compras,
                clave_idempotencia=uuid.uuid4(),
            )
        decidir_autorizacion(
            autorizacion_id=pendiente.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Aprobada",
        )
        autorizacion = pendiente
        ordenes, creada = crear_ordenes_desde_autorizacion(
            autorizacion_id=autorizacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(),
        )
        repetidas, creada_2 = crear_ordenes_desde_autorizacion(
            autorizacion_id=autorizacion.pk, usuario=self.compras,
            clave_idempotencia=uuid.uuid4(),
        )
        self.assertTrue(creada)
        self.assertFalse(creada_2)
        self.assertEqual([o.pk for o in ordenes], [o.pk for o in repetidas])
        self.assertEqual(ordenes[0].partidas.get().destino_snapshot, [])

    def test_pago_no_excede_autorizado_y_direccion_requiere_facultad_diferenciada(self):
        orden = self.crear_orden()
        with self.assertRaises(ValidationError):
            solicitar_pago(
                orden_id=orden.pk, usuario=self.compras,
                importe=orden.total_autorizado + 1, beneficiario="Proveedor de prueba",
                clave_idempotencia=uuid.uuid4(),
            )
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("200"),
            beneficiario="Proveedor de prueba", datos_enmascarados="Cuenta terminación 0000",
            clave_idempotencia=uuid.uuid4(),
        )
        with self.assertRaises(PermissionDenied):
            registrar_pago_externo(
                solicitud_id=solicitud.pk, usuario=self.sin_permiso,
                estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("100"),
                fecha_pago=timezone.now(), referencia="OPERACION-DEMO",
                comprobante=SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
            )

    def test_pagos_parciales_no_superan_solicitud_y_no_confirman_proveedor(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("200"),
            beneficiario="Proveedor de prueba", clave_idempotencia=uuid.uuid4(),
        )
        # La facultad de pago es deliberadamente distinta de editar o autorizar.
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_registrar_pago = True
        permiso.save(update_fields=["puede_registrar_pago"])
        clave = uuid.uuid4()
        pago, creado = registrar_pago_externo(
            solicitud_id=solicitud.pk, usuario=self.direccion,
            estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("100"),
            fecha_pago=timezone.now(), referencia="OPERACION-1",
            comprobante=SimpleUploadedFile("comprobante1.pdf", b"%PDF-1.4\n%%EOF"),
            clave_idempotencia=clave,
        )
        repetido, creado_2 = registrar_pago_externo(
            solicitud_id=solicitud.pk, usuario=self.direccion,
            estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("100"),
            fecha_pago=timezone.now(), referencia="OPERACION-1",
            comprobante=SimpleUploadedFile("comprobante1.pdf", b"%PDF-1.4\n%%EOF"),
            clave_idempotencia=clave,
        )
        self.assertTrue(creado)
        self.assertFalse(creado_2)
        self.assertEqual(pago.pk, repetido.pk)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, SolicitudPagoCompra.Estado.EN_VERIFICACION)
        with self.assertRaises(ValidationError):
            registrar_pago_externo(
                solicitud_id=solicitud.pk, usuario=self.direccion,
                estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("101"),
                fecha_pago=timezone.now(), referencia="OPERACION-2",
                comprobante=SimpleUploadedFile("comprobante2.pdf", b"%PDF-1.4\n%%EOF"),
                clave_idempotencia=uuid.uuid4(),
            )
        self.assertFalse(hasattr(orden, "confirmacion_proveedor"))

    def test_confirmacion_y_entregas_parciales_no_crean_inventario(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("200"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_registrar_pago = True
        permiso.save(update_fields=["puede_registrar_pago"])
        registrar_pago_externo(
            solicitud_id=solicitud.pk, usuario=self.direccion,
            estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("200"),
            fecha_pago=timezone.now(), referencia="OPERACION-PROVEEDOR",
            comprobante=SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
            clave_idempotencia=uuid.uuid4(),
        )
        confirmar_proveedor(
            orden_id=orden.pk, usuario=self.compras, pago_reconocido=True,
            pedido_confirmado=True, numero_pedido="PEDIDO-DEMO",
        )
        partida = orden.partidas.get()
        registrar_envio(
            orden_id=orden.pk, usuario=self.compras, estado="ENVIADO",
            partidas=[(partida, Decimal("1"), Decimal("0"))],
            paqueteria="Paquetería de prueba", guia="GUIA-DEMO",
        )
        with self.assertRaises(ValidationError):
            registrar_envio(
                orden_id=orden.pk, usuario=self.compras, estado="ENVIADO",
                partidas=[(partida, Decimal("2"), Decimal("0"))],
            )
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 0)

    def test_editar_y_autorizar_direccion_no_bastan_para_registrar_pago(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("50"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_editar = True
        permiso.puede_autorizar = True
        permiso.puede_registrar_pago = False
        permiso.save(update_fields=[
            "puede_editar", "puede_autorizar", "puede_registrar_pago",
        ])
        with self.assertRaises(PermissionDenied):
            registrar_pago_externo(
                solicitud_id=solicitud.pk, usuario=self.direccion,
                estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("50"),
                fecha_pago=timezone.now(), referencia="NO-AUTORIZADA",
                comprobante=SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
                clave_idempotencia=uuid.uuid4(),
            )

    def test_solicitudes_acumuladas_no_exceden_orden(self):
        orden = self.crear_orden()
        solicitar_pago(orden_id=orden.pk, usuario=self.compras, importe=Decimal("200"), beneficiario="Proveedor", clave_idempotencia=uuid.uuid4())
        with self.assertRaises(ValidationError):
            solicitar_pago(orden_id=orden.pk, usuario=self.compras, importe=orden.total_autorizado, beneficiario="Proveedor", clave_idempotencia=uuid.uuid4())

    def test_post_pago_exige_facultad_y_evitar_doble_registro(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("50"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        url = reverse("direccion:registrar_pago_compra", args=[solicitud.pk])
        datos = {
            "clave_idempotencia": str(uuid.uuid4()), "estado": "REPORTADO",
            "importe": "50.00", "fecha_pago": timezone.now().strftime("%Y-%m-%dT%H:%M"),
            "referencia": "OPERACION-WEB", "observaciones": "",
            "comprobante": SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"),
        }
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.post(url, datos).status_code, 403)
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_registrar_pago = True
        permiso.save(update_fields=["puede_registrar_pago"])
        datos["comprobante"] = SimpleUploadedFile(
            "comprobante.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf",
        )
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(PagoExternoCompra.objects.filter(solicitud_pago=solicitud).count(), 1)

    def test_bandejas_y_detalles_son_navegables_por_permiso(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("25"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        self.client.force_login(self.compras)
        self.assertEqual(self.client.get(reverse("compras:orden_detalle", args=[orden.pk])).status_code, 200)
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.get(reverse("direccion:solicitudes_pago_compras")).status_code, 200)
        respuesta = self.client.get(reverse("direccion:solicitud_pago_compra_detalle", args=[solicitud.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, "Registrar operación una vez")
        self.assertNotContains(respuesta, "Devolver solicitud")

    def test_usuario_solo_lectura_no_puede_devolver_por_post(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("25"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        self.client.force_login(self.direccion)
        url = reverse("direccion:devolver_pago_compra", args=[solicitud.pk])
        self.assertEqual(self.client.post(url, {"motivo": "No procede"}).status_code, 403)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, SolicitudPagoCompra.Estado.PENDIENTE)
        with self.assertRaises(PermissionDenied):
            devolver_solicitud_pago(solicitud_id=solicitud.pk, usuario=self.direccion, motivo="No procede")

    def test_rol_adicional_habilita_pago_y_devolucion_sin_autorizar_gasto(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("25"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        modulo = ModuloSistema.objects.get(clave="DIRECCION")
        rol = RolSistema.objects.create(
            clave="REPRESENTANTE_LEGAL_PAGOS_PRUEBA", nombre="Representante legal pagos",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=rol, modulo=modulo, puede_ver=True, puede_registrar_pago=True,
            puede_autorizar=False,
        )
        self.sin_permiso.perfil_sistema.roles_adicionales.add(rol)
        self.assertTrue(usuario_tiene_permiso(self.sin_permiso, "DIRECCION", "registrar_pago"))
        self.assertFalse(usuario_tiene_permiso(self.sin_permiso, "DIRECCION", "autorizar"))
        devolver_solicitud_pago(
            solicitud_id=solicitud.pk, usuario=self.sin_permiso,
            motivo="Devuelta mediante facultad formal del rol adicional.",
        )
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, SolicitudPagoCompra.Estado.DEVUELTA)

    def test_dos_paquetes_se_entregan_despues_sin_duplicar_envios_ni_historial(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("200"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_registrar_pago = True
        permiso.save(update_fields=["puede_registrar_pago"])
        registrar_pago_externo(
            solicitud_id=solicitud.pk, usuario=self.direccion,
            estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("200"),
            fecha_pago=timezone.now(), referencia="OPERACION-15-PIEZAS",
            comprobante=SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
            clave_idempotencia=uuid.uuid4(),
        )
        confirmar_proveedor(
            orden_id=orden.pk, usuario=self.compras, pago_reconocido=True,
            pedido_confirmado=True, numero_pedido="PEDIDO-15",
        )
        partida = orden.partidas.get()
        partida.cantidad = Decimal("15")
        partida.save(update_fields=["cantidad"])
        envio_10 = registrar_envio(
            orden_id=orden.pk, usuario=self.compras, estado="ENVIADO",
            partidas=[(partida, Decimal("10"), Decimal("0"))], guia="PAQUETE-10",
        )
        envio_5 = registrar_envio(
            orden_id=orden.pk, usuario=self.compras, estado="ENVIADO",
            partidas=[(partida, Decimal("5"), Decimal("0"))], guia="PAQUETE-5",
        )
        self.assertEqual(orden.envios.count(), 2)
        linea_10, linea_5 = envio_10.partidas.get(), envio_5.partidas.get()
        with self.assertRaises(ValidationError):
            reportar_entrega_envio(
                envio_id=envio_10.pk, usuario=self.compras,
                cantidades={linea_10.pk: Decimal("11")},
            )
        _, actualizada_10 = reportar_entrega_envio(
            envio_id=envio_10.pk, usuario=self.compras,
            cantidades={linea_10.pk: Decimal("10")},
        )
        with self.assertRaises(ValidationError):
            reportar_entrega_envio(
                envio_id=envio_10.pk, usuario=self.compras,
                cantidades={linea_10.pk: Decimal("9")},
            )
        _, actualizada_5 = reportar_entrega_envio(
            envio_id=envio_5.pk, usuario=self.compras,
            cantidades={linea_5.pk: Decimal("5")},
        )
        _, repetida = reportar_entrega_envio(
            envio_id=envio_5.pk, usuario=self.compras,
            cantidades={linea_5.pk: Decimal("5")},
        )
        linea_10.refresh_from_db()
        linea_5.refresh_from_db()
        self.assertTrue(actualizada_10)
        self.assertTrue(actualizada_5)
        self.assertFalse(repetida)
        self.assertEqual(linea_10.cantidad_enviada, Decimal("10"))
        self.assertEqual(linea_5.cantidad_enviada, Decimal("5"))
        self.assertEqual(linea_10.cantidad_entrega_reportada + linea_5.cantidad_entrega_reportada, Decimal("15"))
        self.assertEqual(orden.envios.count(), 2)
        historial = HistorialAdquisicionCompra.objects.filter(
            orden=orden, accion="ENTREGA_PAQUETE_REPORTADA",
        ).order_by("pk")
        self.assertEqual(historial.count(), 2)
        self.assertEqual(historial.first().metadatos["cambios"][0]["anterior"], "0.00")
        self.assertEqual(historial.first().metadatos["cambios"][0]["nueva"], "10")
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 0)

    def test_reportar_entrega_post_exige_compras_editar(self):
        orden = self.crear_orden()
        # Se crea el envío de manera aislada; el objetivo es probar el permiso del POST.
        envio = EnvioOrdenCompra.objects.create(
            orden=orden, estado=EnvioOrdenCompra.Estado.ENVIADO,
            registrado_por=self.compras,
        )
        self.client.force_login(self.sin_permiso)
        respuesta = self.client.post(
            reverse("compras:reportar_entrega_envio", args=[envio.pk]), {},
        )
        self.assertEqual(respuesta.status_code, 403)

    def test_entrega_real_actualiza_orden_y_post_idempotente_no_la_toca(self):
        orden = self.crear_orden()
        envio = EnvioOrdenCompra.objects.create(
            orden=orden, estado=EnvioOrdenCompra.Estado.ENVIADO,
            registrado_por=self.compras,
        )
        partida_orden = orden.partidas.get()
        linea = envio.partidas.create(
            partida_orden=partida_orden, cantidad_enviada=Decimal("1"),
            cantidad_entrega_reportada=Decimal("0"),
        )
        instante_anterior = timezone.now() - timedelta(days=1)
        OrdenCompra.objects.filter(pk=orden.pk).update(actualizado_en=instante_anterior)
        _, actualizada = reportar_entrega_envio(
            envio_id=envio.pk, usuario=self.compras,
            cantidades={linea.pk: Decimal("1")},
        )
        orden.refresh_from_db()
        self.assertTrue(actualizada)
        self.assertGreater(orden.actualizado_en, instante_anterior)
        fecha_tras_cambio = orden.actualizado_en
        historial_tras_cambio = orden.historial.count()
        self.client.force_login(self.compras)
        respuesta = self.client.post(
            reverse("compras:reportar_entrega_envio", args=[envio.pk]),
            {f"entregada_{linea.pk}": "1"},
        )
        self.assertEqual(respuesta.status_code, 302)
        orden.refresh_from_db()
        self.assertEqual(orden.actualizado_en, fecha_tras_cambio)
        self.assertEqual(orden.historial.count(), historial_tras_cambio)

    def test_post_solicitud_pago_mapea_datos_enmascarados_y_oculta_idempotencia(self):
        orden = self.crear_orden()
        self.client.force_login(self.compras)
        respuesta = self.client.get(reverse("compras:orden_detalle", args=[orden.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, "Clave idempotencia")
        respuesta = self.client.post(reverse("compras:solicitar_pago", args=[orden.pk]), {
            "clave_idempotencia": str(uuid.uuid4()),
            "importe": "50.00",
            "beneficiario": "Proveedor autorizado",
            "datos_bancarios_enmascarados": "Cuenta terminación 4321",
            "concepto": "Pedido aislado",
            "vencimiento": "",
            "observaciones": "Sin datos bancarios sensibles.",
        })
        self.assertEqual(respuesta.status_code, 302)
        solicitud = orden.solicitudes_pago.get()
        self.assertEqual(solicitud.datos_bancarios_enmascarados, "Cuenta terminación 4321")
        self.assertEqual(solicitud.concepto_transferencia, "Pedido aislado")

    def test_saldo_agotado_oculta_nueva_solicitud_y_backend_rechaza_exceso(self):
        orden = self.crear_orden()
        solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=orden.total_autorizado,
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        self.client.force_login(self.compras)
        respuesta = self.client.get(reverse("compras:orden_detalle", args=[orden.pk]))
        self.assertContains(respuesta, "Todo el importe autorizado ya está comprometido")
        self.assertNotContains(respuesta, "Preparar nueva solicitud de pago")
        with self.assertRaises(ValidationError):
            solicitar_pago(
                orden_id=orden.pk, usuario=self.compras, importe=Decimal("1.00"),
                beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
            )

    def test_actualizacion_parcial_proveedor_conserva_confirmaciones(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("50"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_registrar_pago = True
        permiso.save(update_fields=["puede_registrar_pago"])
        registrar_pago_externo(
            solicitud_id=solicitud.pk, usuario=self.direccion,
            estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("50"),
            fecha_pago=timezone.now(), referencia="OPERACION-CONSERVADA",
            comprobante=SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
            clave_idempotencia=uuid.uuid4(),
        )
        confirmar_proveedor(
            orden_id=orden.pk, usuario=self.compras, pago_reconocido=True,
            pedido_confirmado=True, numero_pedido="PEDIDO-CONSERVADO",
            entrega_estimada="2026-11-15",
        )
        confirmar_proveedor(
            orden_id=orden.pk, usuario=self.compras,
            incidencia="Seguimiento sin sobrescribir la confirmación.",
        )
        confirmacion = ConfirmacionProveedorCompra.objects.get(orden=orden)
        self.assertTrue(confirmacion.pago_reconocido)
        self.assertTrue(confirmacion.pedido_confirmado)
        self.assertEqual(confirmacion.numero_pedido_externo, "PEDIDO-CONSERVADO")
        self.assertEqual(str(confirmacion.entrega_estimada), "2026-11-15")

    def test_pago_total_oculta_formulario_y_conserva_separacion_de_estados(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("50"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_registrar_pago = True
        permiso.save(update_fields=["puede_registrar_pago"])
        registrar_pago_externo(
            solicitud_id=solicitud.pk, usuario=self.direccion,
            estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("50"),
            fecha_pago=timezone.now(), referencia="OPERACION-SALDO-CERO",
            comprobante=SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
            clave_idempotencia=uuid.uuid4(),
        )
        self.client.force_login(self.direccion)
        respuesta = self.client.get(reverse("direccion:solicitud_pago_compra_detalle", args=[solicitud.pk]))
        self.assertContains(respuesta, "ya no tiene saldo pendiente")
        self.assertNotContains(respuesta, "Registrar transferencia reportada")
        self.assertContains(respuesta, "Proveedor confirma")

    def test_direccion_muestra_confirmacion_y_pedido_desde_el_proveedor(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("50"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_registrar_pago = True
        permiso.save(update_fields=["puede_registrar_pago"])
        registrar_pago_externo(
            solicitud_id=solicitud.pk, usuario=self.direccion,
            estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("50"),
            fecha_pago=timezone.now(), referencia="OPERACION-INDICADORES",
            comprobante=SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
            clave_idempotencia=uuid.uuid4(),
        )
        confirmar_proveedor(
            orden_id=orden.pk, usuario=self.compras, pago_reconocido=True,
            pedido_confirmado=True, numero_pedido="PEDIDO-INDICADORES",
        )
        self.client.force_login(self.direccion)
        respuesta = self.client.get(
            reverse("direccion:solicitud_pago_compra_detalle", args=[solicitud.pk]),
        )
        self.assertContains(
            respuesta, '<span class="is-complete">Proveedor confirma</span>', html=True,
        )
        self.assertContains(
            respuesta, '<span class="is-complete">Pedido confirmado</span>', html=True,
        )

    def test_envio_completo_oculta_formulario_nuevo_y_muestra_historico(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("50"),
            beneficiario="Proveedor", clave_idempotencia=uuid.uuid4(),
        )
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_registrar_pago = True
        permiso.save(update_fields=["puede_registrar_pago"])
        registrar_pago_externo(
            solicitud_id=solicitud.pk, usuario=self.direccion,
            estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("50"),
            fecha_pago=timezone.now(), referencia="OPERACION-LOGISTICA",
            comprobante=SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
            clave_idempotencia=uuid.uuid4(),
        )
        confirmar_proveedor(
            orden_id=orden.pk, usuario=self.compras, pago_reconocido=True,
            pedido_confirmado=True, numero_pedido="PEDIDO-LOGISTICA",
        )
        partida = orden.partidas.get()
        envio = registrar_envio(
            orden_id=orden.pk, usuario=self.compras, estado="ENVIADO",
            partidas=[(partida, partida.cantidad, Decimal("0"))], guia="GUIA-COMPLETA",
        )
        self.client.force_login(self.compras)
        respuesta = self.client.get(reverse("compras:orden_detalle", args=[orden.pk]))
        self.assertContains(respuesta, "GUIA-COMPLETA")
        self.assertContains(respuesta, "Todas las cantidades ordenadas ya fueron distribuidas")
        self.assertNotContains(respuesta, "Registrar envío nuevo")
        self.assertEqual(EnvioOrdenCompra.objects.filter(orden=orden).count(), 1)
        self.assertEqual(envio.partidas.count(), 1)
