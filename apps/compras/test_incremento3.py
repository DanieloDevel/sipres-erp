import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.almacen.models import AlmacenFisico, CategoriaAlmacen, ProductoAlmacen, UnidadMedidaAlmacen
from apps.sistema.models import (
    ModuloSistema, NotificacionSistema, PerfilUsuarioSistema, PermisoRolModulo,
    PermisoUsuarioModulo, RolSistema,
)

from .models import (
    ComparativoCompra, CotizacionProveedor, DelegacionAutorizacionCompra,
    HistorialAutorizacionCompra, PartidaCotizacionProveedor,
    PartidaSolicitudCompra, Proveedor, SeleccionPropuestaCompra,
    SolicitudAutorizacionCompra, SolicitudCompra,
)
from .services.autorizaciones import (
    decidir_autorizacion, delegar_autorizacion, enviar_autorizacion,
    revocar_delegacion,
)


class ComprasIncrementoTresTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.compras = User.objects.create_user("compras-inc3", password="test")
        cls.direccion = User.objects.create_user("direccion-inc3", password="test")
        cls.delegada = User.objects.create_user("delegada-inc3", password="test")
        cls.sin_permiso = User.objects.create_user("sin-inc3", password="test")
        mod_compras, _ = ModuloSistema.objects.get_or_create(clave="COMPRAS", defaults={"nombre": "Compras"})
        mod_direccion, _ = ModuloSistema.objects.get_or_create(clave="DIRECCION", defaults={"nombre": "Dirección"})
        for usuario in (cls.compras, cls.direccion, cls.delegada, cls.sin_permiso):
            PerfilUsuarioSistema.objects.create(usuario=usuario, activo=True)
        PermisoUsuarioModulo.objects.create(
            perfil=cls.compras.perfil_sistema, modulo=mod_compras,
            puede_ver=True, puede_crear=True, puede_editar=True,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=cls.direccion.perfil_sistema, modulo=mod_direccion,
            puede_ver=True, puede_autorizar=True,
        )
        rol = RolSistema.objects.create(
            clave="COMPRAS_JEFATURA_DELEGABLE", nombre="Jefatura delegable",
            area=RolSistema.AreaSistema.COMPRAS, jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        PermisoRolModulo.objects.create(rol=rol, modulo=mod_compras, puede_ver=True, puede_autorizar=True)
        cls.delegada.perfil_sistema.roles_adicionales.add(rol)
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza inc3", clave="PZA-I3")
        categoria = CategoriaAlmacen.objects.create(nombre="Categoría inc3")
        cls.producto = ProductoAlmacen.objects.create(
            codigo="PRD-I3-1", nombre="Equipo inc3", categoria=categoria, unidad=cls.unidad,
        )
        cls.almacen = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén inc3")
        cls.proveedor = Proveedor.objects.create(
            nombre="Proveedor inc3", creado_por=cls.compras, actualizado_por=cls.compras,
        )

    def setUp(self):
        self.solicitud = SolicitudCompra.objects.create(
            origen=SolicitudCompra.Origen.REABASTECIMIENTO,
            almacen_solicitante=self.almacen, motivo="Autorización inc3",
            solicitada_por=self.compras,
        )
        self.partida = PartidaSolicitudCompra.objects.create(
            solicitud=self.solicitud, producto=self.producto, unidad=self.unidad,
            descripcion_snapshot="Equipo inc3", unidad_snapshot="PZA-I3",
            cantidad_solicitada=Decimal("2"), estado_revision="PROCEDE", orden=1,
        )
        self.cotizacion = CotizacionProveedor.objects.create(
            solicitud=self.solicitud, proveedor=self.proveedor, modalidad="EN_LINEA",
            moneda="MXN", tratamiento_iva="ADICIONAL", tasa_iva=Decimal("16"),
            descuento=Decimal("0"), costo_envio=Decimal("0"), otros_costos=Decimal("0"),
            tratamiento_iva_envio="NO_APLICA", tratamiento_iva_otros="NO_APLICA",
            costos_adicionales_confirmados=True, capturada_por=self.compras,
        )
        self.oferta = PartidaCotizacionProveedor.objects.create(
            cotizacion=self.cotizacion, partida_solicitud=self.partida,
            cantidad_ofertada=Decimal("2"), precio_unitario=Decimal("100"),
            descripcion_ofertada="Equipo inc3", disponible=True,
        )
        self.comparativo = ComparativoCompra.objects.create(
            solicitud=self.solicitud, estado=ComparativoCompra.Estado.PREPARADO,
            preparado_por=self.compras, preparado_en=timezone.now(),
        )
        SeleccionPropuestaCompra.objects.create(
            comparativo=self.comparativo, partida_solicitud=self.partida,
            oferta=self.oferta, cantidad=Decimal("2"), justificacion="Mejor propuesta",
            seleccionada_por=self.compras,
        )

    def enviar(self, clave=None):
        return enviar_autorizacion(
            comparativo_id=self.comparativo.pk, usuario=self.compras,
            observaciones="Revisión económica", clave_idempotencia=clave or uuid.uuid4(),
        )[0]

    def test_envio_inmutable_idempotente_y_sin_efectos_operativos(self):
        clave = uuid.uuid4()
        autorizacion, creada = enviar_autorizacion(
            comparativo_id=self.comparativo.pk, usuario=self.compras,
            observaciones="Presentar", clave_idempotencia=clave,
        )
        repetida, creada_2 = enviar_autorizacion(
            comparativo_id=self.comparativo.pk, usuario=self.compras,
            observaciones="Presentar", clave_idempotencia=clave,
        )
        self.assertTrue(creada)
        self.assertFalse(creada_2)
        self.assertEqual(autorizacion.pk, repetida.pk)
        self.assertEqual(autorizacion.totales_por_moneda, {"MXN": "232.00"})
        self.assertEqual(autorizacion.snapshot_economico["selecciones"][0]["proveedor"], self.proveedor.nombre)
        self.assertFalse(hasattr(autorizacion, "pago"))
        with self.assertRaises(ValidationError):
            enviar_autorizacion(
                comparativo_id=self.comparativo.pk, usuario=self.compras,
                observaciones="Duplicada", clave_idempotencia=uuid.uuid4(),
            )

    def test_direccion_autoriza_una_sola_vez_y_conserva_historial(self):
        autorizacion = self.enviar()
        decidir_autorizacion(
            autorizacion_id=autorizacion.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Dentro de presupuesto",
        )
        autorizacion.refresh_from_db()
        self.assertEqual(autorizacion.estado, SolicitudAutorizacionCompra.Estado.AUTORIZADA)
        self.assertEqual(autorizacion.decidida_por, self.direccion)
        self.assertTrue(autorizacion.historial.filter(accion=HistorialAutorizacionCompra.Accion.AUTORIZADA).exists())
        with self.assertRaises(ValidationError):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.direccion,
                decision="AUTORIZAR",
            )

    def test_rechazo_y_devolucion_exigen_motivo(self):
        autorizacion = self.enviar()
        with self.assertRaises(ValidationError):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.direccion,
                decision="DEVOLVER", observaciones="",
            )
        decidir_autorizacion(
            autorizacion_id=autorizacion.pk, usuario=self.direccion,
            decision="RECHAZAR", observaciones="Condiciones insuficientes",
        )
        autorizacion.refresh_from_db()
        self.assertEqual(autorizacion.estado, SolicitudAutorizacionCompra.Estado.RECHAZADA)

    def test_cambio_economico_impide_autorizar_version_obsoleta(self):
        autorizacion = self.enviar()
        self.oferta.precio_unitario = Decimal("110")
        self.oferta.save()
        with self.assertRaises(ValidationError):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.direccion,
                decision="AUTORIZAR",
            )

    def test_delegacion_es_exclusiva_revocable_y_limitada(self):
        autorizacion = self.enviar()
        with self.assertRaises(PermissionDenied):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.delegada,
                decision="AUTORIZAR",
            )
        with self.assertRaises(PermissionDenied):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.sin_permiso,
                decision="AUTORIZAR",
            )
        delegacion = delegar_autorizacion(
            autorizacion_id=autorizacion.pk, delegante=self.direccion,
            delegado=self.delegada, alcance="Decidir esta versión",
            monto_limite=Decimal("300"), moneda_limite="MXN",
        )
        revocar_delegacion(
            delegacion_id=delegacion.pk, autorizacion_id=autorizacion.pk,
            usuario=self.direccion,
        )
        with self.assertRaises(PermissionDenied):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.delegada,
                decision="AUTORIZAR",
            )
        delegacion = delegar_autorizacion(
            autorizacion_id=autorizacion.pk, delegante=self.direccion,
            delegado=self.delegada, alcance="Segunda delegación",
            monto_limite=Decimal("200"), moneda_limite="MXN",
        )
        with self.assertRaises(ValidationError):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.delegada,
                decision="AUTORIZAR",
            )
        delegacion.monto_limite = Decimal("300")
        delegacion.save(update_fields=["monto_limite"])
        decidir_autorizacion(
            autorizacion_id=autorizacion.pk, usuario=self.delegada,
            decision="AUTORIZAR", observaciones="Delegación válida",
        )
        delegacion.refresh_from_db()
        self.assertEqual(delegacion.estado, DelegacionAutorizacionCompra.Estado.UTILIZADA)

    def test_delegacion_vencida_no_habilita_decision(self):
        autorizacion = self.enviar()
        delegacion = delegar_autorizacion(
            autorizacion_id=autorizacion.pk, delegante=self.direccion,
            delegado=self.delegada, alcance="Temporal",
            vence_en=timezone.now() + timedelta(hours=1),
        )
        DelegacionAutorizacionCompra.objects.filter(pk=delegacion.pk).update(
            vence_en=timezone.now() - timedelta(seconds=1),
        )
        with self.assertRaises(PermissionDenied):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.delegada,
                decision="AUTORIZAR",
            )
        delegacion.refresh_from_db()
        self.assertFalse(delegacion.vigente)

    def test_delegacion_no_sustituye_permiso_efectivo_activo(self):
        autorizacion = self.enviar()
        delegar_autorizacion(
            autorizacion_id=autorizacion.pk, delegante=self.direccion,
            delegado=self.delegada, alcance="Operación concreta",
        )
        self.client.force_login(self.delegada)
        detalle = self.client.get(
            reverse("direccion:autorizacion_compra_detalle", args=[autorizacion.pk])
        )
        self.assertContains(detalle, "Registrar decisión")
        rol = RolSistema.objects.get(clave="COMPRAS_JEFATURA_DELEGABLE")
        rol.activo = False
        rol.save(update_fields=["activo"])
        detalle = self.client.get(
            reverse("direccion:autorizacion_compra_detalle", args=[autorizacion.pk])
        )
        self.assertEqual(detalle.status_code, 200)
        self.assertNotContains(detalle, "Registrar decisión")
        with self.assertRaises(PermissionDenied):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.delegada,
                decision="AUTORIZAR",
            )

    def test_endpoints_protegen_post_y_bandeja_direccion(self):
        autorizacion = self.enviar()
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.get(reverse("direccion:autorizaciones_compras")).status_code, 403)
        self.assertEqual(self.client.post(
            reverse("direccion:autorizacion_compra_decidir", args=[autorizacion.pk]),
            {"decision": "AUTORIZAR", "observaciones": "Ataque"},
        ).status_code, 403)
        self.client.force_login(self.direccion)
        respuesta = self.client.get(reverse("direccion:autorizaciones_compras"))
        self.assertContains(respuesta, autorizacion.folio)
        detalle = self.client.get(reverse("direccion:autorizacion_compra_detalle", args=[autorizacion.pk]))
        self.assertContains(detalle, "Autorizar gasto presentado")
        self.assertContains(detalle, "no ejecuta compras")

    def test_notifica_a_direccion_y_al_solicitante_sin_envios_externos(self):
        with self.captureOnCommitCallbacks(execute=True):
            autorizacion = self.enviar()
        self.assertTrue(NotificacionSistema.objects.filter(
            modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
            referencia_id=autorizacion.pk,
        ).exists())
        with self.captureOnCommitCallbacks(execute=True):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.direccion,
                decision="AUTORIZAR", observaciones="Autorizada",
            )
        notificacion = NotificacionSistema.objects.get(
            modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
            usuario_destino=self.compras, referencia_id=autorizacion.pk,
            referencia_modelo="compras.SolicitudAutorizacionCompra",
        )
        self.assertEqual(
            notificacion.mensaje,
            f"{self.direccion.username} autorizó {autorizacion.folio}.",
        )
        self.assertFalse(NotificacionSistema.objects.filter(
            referencia_modelo="compras.DecisionAutorizacionCompra",
        ).exists())

    def test_notificacion_identifica_decision_por_delegacion_especifica(self):
        autorizacion = self.enviar()
        delegar_autorizacion(
            autorizacion_id=autorizacion.pk, delegante=self.direccion,
            delegado=self.delegada, alcance="Decidir exclusivamente esta operación",
        )
        with self.captureOnCommitCallbacks(execute=True):
            decidir_autorizacion(
                autorizacion_id=autorizacion.pk, usuario=self.delegada,
                decision="AUTORIZAR", observaciones="Dentro del alcance delegado",
            )
        notificacion = NotificacionSistema.objects.get(
            modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
            usuario_destino=self.compras,
            referencia_modelo="compras.SolicitudAutorizacionCompra",
            referencia_id=autorizacion.pk,
        )
        self.assertEqual(
            notificacion.mensaje,
            f"{self.delegada.username} autorizó {autorizacion.folio} "
            "mediante delegación específica de Dirección.",
        )
