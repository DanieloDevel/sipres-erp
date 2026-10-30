"""INC 5C.3: reservas protegidas dentro del flujo normal de vales."""

from datetime import timedelta
from decimal import Decimal
import base64
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.almacen.models import (
    DevolucionAlmacenDetalle,
    EvidenciaEntregaAlmacen,
    ExistenciaAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ReservaMaterialAlmacen,
    ValeSalidaAlmacen,
)
from apps.almacen.services.devoluciones import registrar_devolucion_vale
from apps.almacen.services.entregas import (
    confirmar_entrega_preparacion,
    generar_vale_preparacion,
)
from apps.almacen.services.paqueteria import ingresar_reabastecimiento
from apps.almacen.services.preparaciones import cerrar_preparacion_para_entrega
from apps.almacen.services.reservas import (
    ErrorReservaMaterial,
    liberar_reservas_detalle,
)
from apps.compras.models import IngresoProtegidoDestinoCompra
from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, PersonaOperativa, PersonalExterno
from apps.sistema.models import RolSistema

from . import test_incremento5c2 as inc5c2


class ComprasIncrementoCincoC3Tests(inc5c2.ComprasIncrementoCincoC2Tests):
    """Añade escenarios de extremo a extremo sobre los fixtures de INC 5C.2."""

    def _tecnico_externo(self):
        rol, _ = RolSistema.objects.get_or_create(
            clave=RolSistema.clave_institucional(
                RolSistema.AreaSistema.TECNICOS,
                RolSistema.Jerarquia.OPERATIVO_AREA,
            ),
            defaults={
                "nombre": "Técnicos / Operativo INC 5C.3",
                "area": RolSistema.AreaSistema.TECNICOS,
                "jerarquia": RolSistema.Jerarquia.OPERATIVO_AREA,
            },
        )
        self.compras.perfil_sistema.roles_adicionales.add(rol)
        area, _ = Area.objects.get_or_create(nombre="Técnicos INC 5C.3")
        empresa = Empresa.objects.create(
            nombre_comercial="Empresa técnica INC 5C.3",
            razon_social="Empresa técnica INC 5C.3",
        )
        externo = PersonalExterno.objects.create(
            usuario=self.compras,
            empresa=empresa,
            area=area,
            nombre="Técnico",
            apellido_paterno="Externo",
            modalidad="Servicio técnico autorizado",
            fecha_inicio=timezone.localdate() - timedelta(days=10),
        )
        return PersonaOperativa.objects.create(
            personal_externo=externo,
            usuario=self.compras,
        )

    def _cerrar_y_generar_vale(self, escenario):
        preparacion = escenario["detalle_preparacion"].preparacion
        tecnico = self._tecnico_externo()
        preparacion.instaladores_operativos.add(tecnico)
        horario = timezone.localtime() - timedelta(minutes=1)
        preparacion.fecha_programada = horario.date()
        preparacion.hora_programada = horario.time().replace(
            second=0, microsecond=0
        )
        preparacion.save(
            update_fields=["fecha_programada", "hora_programada", "actualizado_en"]
        )
        cerrar_preparacion_para_entrega(preparacion.pk, self.compras)
        vale, existente = generar_vale_preparacion(preparacion.pk, self.compras)
        self.assertFalse(existente)
        return preparacion, vale, tecnico

    def _agregar_evidencias(self, vale):
        tipos = [
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ]
        if vale.detalles.filter(
            tipo_control=self.producto.TipoControl.RETORNABLE
        ).exists():
            tipos.append(EvidenciaEntregaAlmacen.Tipo.HERRAMIENTA_DETALLE)
        for tipo in tipos:
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale,
                tipo=tipo,
                archivo=SimpleUploadedFile(
                    f"inc5c3-{tipo}.jpg", b"imagen", content_type="image/jpeg"
                ),
                cargada_por=self.compras,
            )

    @staticmethod
    def _imagen_valida(nombre):
        return SimpleUploadedFile(
            nombre,
            base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
            ),
            content_type="image/png",
        )

    def _flujo_protegido_listo(self, *, retornable=False):
        escenario = self.escenario_servicio()
        detalle = escenario["detalle_preparacion"]
        detalle.cantidad_objetivo = Decimal("1.00")
        detalle.save(update_fields=["cantidad_objetivo", "actualizado_en"])
        self.producto.tipo_control = (
            self.producto.TipoControl.RETORNABLE
            if retornable
            else self.producto.TipoControl.CONSUMIBLE
        )
        self.producto.save(update_fields=["tipo_control", "actualizado_en"])
        ingresar_reabastecimiento(
            paquete_id=escenario["paquete"].pk, usuario=self.compras
        )
        preparacion, vale, tecnico = self._cerrar_y_generar_vale(escenario)
        return escenario, preparacion, vale, tecnico

    def test_reserva_protegida_pasa_a_vale_y_entrega_sin_doble_salida(self):
        escenario, preparacion, vale, tecnico = self._flujo_protegido_listo()
        traza = IngresoProtegidoDestinoCompra.objects.get()
        existencia = traza.entrada_inventario.existencia
        self.assertEqual(vale.detalles.get().reserva_id, traza.reserva_id)
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("1.00"))
        self.assertEqual(existencia.cantidad_reservada, Decimal("1.00"))

        self._agregar_evidencias(vale)
        resultado = confirmar_entrega_preparacion(
            preparacion.pk,
            self.compras,
            receptor_persona_id=tecnico.pk,
        )
        self.assertFalse(resultado.sin_cambios)
        existencia.refresh_from_db()
        traza.reserva.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("0.00"))
        self.assertEqual(existencia.cantidad_reservada, Decimal("0.00"))
        self.assertEqual(traza.reserva.estado, ReservaMaterialAlmacen.Estado.CONSUMIDA)

        repetido = confirmar_entrega_preparacion(preparacion.pk, self.compras)
        self.assertTrue(repetido.sin_cambios)
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("0.00"))
        self.assertEqual(preparacion.vales_salida.count(), 1)

    def test_material_mixto_stock_y_compra_comparten_vale_sin_reapartar(self):
        escenario = self.escenario_servicio()
        detalle = escenario["detalle_preparacion"]
        existencia = ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=escenario["contenido"].ubicacion_destino,
            cantidad_total=Decimal("1.00"),
            cantidad_reservada=Decimal("1.00"),
        )
        ReservaMaterialAlmacen.objects.create(
            detalle_preparacion=detalle,
            existencia=existencia,
            cantidad=Decimal("1.00"),
            reservada_por=self.compras,
        )
        ingresar_reabastecimiento(
            paquete_id=escenario["paquete"].pk, usuario=self.compras
        )
        _, vale, _ = self._cerrar_y_generar_vale(escenario)
        self.assertEqual(vale.detalles.count(), 2)
        self.assertEqual(
            vale.detalles.filter(
                reserva__origen_compra_protegida__isnull=False
            ).count(),
            1,
        )

    def test_reserva_protegida_no_puede_liberarse_desde_control_general(self):
        escenario = self.escenario_servicio()
        escenario["detalle_preparacion"].cantidad_objetivo = Decimal("1.00")
        escenario["detalle_preparacion"].save(
            update_fields=["cantidad_objetivo", "actualizado_en"]
        )
        ingresar_reabastecimiento(
            paquete_id=escenario["paquete"].pk, usuario=self.compras
        )
        with self.assertRaisesRegex(ErrorReservaMaterial, "reserva protegida"):
            liberar_reservas_detalle(
                escenario["detalle_preparacion"].pk, self.compras
            )
        traza = IngresoProtegidoDestinoCompra.objects.get()
        traza.reserva.refresh_from_db()
        traza.entrada_inventario.existencia.refresh_from_db()
        self.assertEqual(traza.reserva.estado, ReservaMaterialAlmacen.Estado.ACTIVA)
        self.assertEqual(
            traza.entrada_inventario.existencia.cantidad_reservada,
            Decimal("1.00"),
        )

    def test_devolucion_de_compra_protegida_reintegra_existencia_de_origen(self):
        _, preparacion, vale, tecnico = self._flujo_protegido_listo(
            retornable=True
        )
        self._agregar_evidencias(vale)
        confirmar_entrega_preparacion(
            preparacion.pk,
            self.compras,
            receptor_persona_id=tecnico.pk,
        )
        detalle_vale = vale.detalles.get()
        existencia = detalle_vale.existencia_origen
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("0.00"))

        registrar_devolucion_vale(
            vale.pk,
            self.compras,
            uuid4(),
            {
                detalle_vale.pk: {
                    "cantidad": "1.00",
                    "condicion": DevolucionAlmacenDetalle.Condicion.BUENO,
                }
            },
            foto_general=self._imagen_valida("regreso-inc5c3.png"),
        )
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("1.00"))
        self.assertTrue(
            IngresoProtegidoDestinoCompra.objects.filter(
                reserva__detalle_vale_salida=detalle_vale
            ).exists()
        )

    def test_pantalla_muestra_cadena_compra_reserva_vale(self):
        _, preparacion, vale, _ = self._flujo_protegido_listo()
        self.client.force_login(self.compras)
        respuesta = self.client.get(
            reverse("almacen:preparacion_servicio", args=[preparacion.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Material adquirido para este servicio")
        self.assertContains(respuesta, vale.folio)
        self.assertContains(respuesta, "Compra protegida")

    def test_post_liberacion_protegida_no_cambia_inventario(self):
        escenario = self.escenario_servicio()
        detalle = escenario["detalle_preparacion"]
        detalle.cantidad_objetivo = Decimal("1.00")
        detalle.save(update_fields=["cantidad_objetivo", "actualizado_en"])
        ingresar_reabastecimiento(
            paquete_id=escenario["paquete"].pk, usuario=self.compras
        )
        traza = IngresoProtegidoDestinoCompra.objects.get()
        existencia = traza.entrada_inventario.existencia
        self.client.force_login(self.compras)
        respuesta = self.client.post(
            reverse(
                "almacen:actualizar_apartado_preparacion",
                args=[detalle.preparacion_id, detalle.pk],
            ),
            {"accion": "liberar"},
        )
        self.assertEqual(respuesta.status_code, 302)
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_reservada, Decimal("1.00"))

    def test_post_entrega_sin_permiso_no_consume_reserva_protegida(self):
        _, preparacion, vale, _ = self._flujo_protegido_listo()
        self._agregar_evidencias(vale)
        traza = IngresoProtegidoDestinoCompra.objects.get()
        self.client.force_login(self.sin_permiso)
        respuesta = self.client.post(
            reverse("almacen:confirmar_entrega_servicio", args=[preparacion.pk])
        )
        self.assertEqual(respuesta.status_code, 403)
        traza.reserva.refresh_from_db()
        traza.entrada_inventario.existencia.refresh_from_db()
        self.assertEqual(traza.reserva.estado, ReservaMaterialAlmacen.Estado.ACTIVA)
        self.assertEqual(
            traza.entrada_inventario.existencia.cantidad_total, Decimal("1.00")
        )
