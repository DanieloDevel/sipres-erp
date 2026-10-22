from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.sistema.models import EventoOperativo

from .models import (
    Area, AvisoInfonavit, CreditoInfonavit, IncapacidadTrabajador,
    PermisoLaboral, Puesto, Trabajador,
)
from .services.infonavit_service import (
    registrar_aviso_infonavit, sincronizar_declaracion_trabajador,
    verificar_credito_infonavit,
)
from .services.incapacidades_service import confirmar_reincorporacion_incapacidad
from .services.permisos_laborales_service import cambiar_estado_permiso, registrar_permiso


class AuditoriaRrhhOperativaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="auditor-rh", password="prueba"
        )
        cls.trabajador = Trabajador.objects.create(
            nombre="PERSONA", apellido_paterno="PRUEBA", sexo="FEMENINO",
            curp="CURPAUDITORIA00001", rfc="RFCAUDITOR001",
            area=Area.objects.create(nombre="Área auditoría"),
            puesto=Puesto.objects.create(nombre="Puesto auditoría"),
            salario_real_diario="500.00", estado_laboral="ACTIVO",
        )

    def test_permiso_registra_un_evento_por_operacion_sin_motivo(self):
        inicio = timezone.localdate() + timedelta(days=30)
        permiso = registrar_permiso(PermisoLaboral(
            trabajador=self.trabajador, fecha_inicio=inicio,
            fecha_fin=inicio + timedelta(days=1), motivo="Dato privado",
        ), self.usuario)
        cambiar_estado_permiso(
            permiso.pk, self.usuario, "AUTORIZADO", "Observación privada"
        )
        self.assertEqual(
            EventoOperativo.objects.filter(
                accion="PERMISO_LABORAL_REGISTRADO"
            ).count(), 1,
        )
        evento = EventoOperativo.objects.get(
            accion="PERMISO_LABORAL_ESTADO_CAMBIADO"
        )
        self.assertNotIn("Observación privada", str(evento.metadatos))
        self.assertNotIn("Dato privado", str(evento.antes) + str(evento.despues))

    def test_reincorporacion_no_expone_datos_clinicos(self):
        fin = timezone.localdate() - timedelta(days=1)
        incapacidad = IncapacidadTrabajador.objects.create(
            trabajador=self.trabajador, fecha_inicio=fin - timedelta(days=2),
            fecha_fin=fin, registrado_por=self.usuario,
        )
        confirmar_reincorporacion_incapacidad(
            incapacidad=incapacidad,
            resultado=IncapacidadTrabajador.EstadoReincorporacion.REINCORPORADO,
            fecha_reincorporacion=timezone.localdate(),
            observaciones="Información clínica que no debe registrarse",
            usuario=self.usuario,
        )
        evento = EventoOperativo.objects.get(
            accion="INCAPACIDAD_REINCORPORACION_CONFIRMADA"
        )
        serializado = str(evento.antes) + str(evento.despues) + str(evento.metadatos)
        self.assertNotIn("clínica", serializado)
        self.assertEqual(evento.referencias["trabajador_id"], self.trabajador.pk)

    def test_fallo_de_auditoria_revierte_permiso(self):
        inicio = timezone.localdate() + timedelta(days=60)
        with patch(
            "apps.recursos_humanos.services.permisos_laborales_service.registrar_evento_rrhh",
            side_effect=RuntimeError("auditoría indisponible"),
        ), self.assertRaises(RuntimeError):
            registrar_permiso(PermisoLaboral(
                trabajador=self.trabajador, fecha_inicio=inicio,
                fecha_fin=inicio + timedelta(days=1), motivo="Prueba",
            ), self.usuario)
        self.assertFalse(PermisoLaboral.objects.exists())

    def test_infonavit_audita_sin_identificadores_ni_importes_sensibles(self):
        self.trabajador.tiene_credito_infonavit = True
        self.trabajador.numero_credito_infonavit = "CREDITO-SECRETO-123"
        self.trabajador.save(update_fields=[
            "tiene_credito_infonavit", "numero_credito_infonavit"
        ])
        credito, creado = sincronizar_declaracion_trabajador(
            self.trabajador, actor=self.usuario
        )
        self.assertTrue(creado)
        verificar_credito_infonavit(
            credito=credito, numero_credito="CREDITO-SECRETO-123",
            fecha_verificacion=date(2026, 10, 1), usuario=self.usuario,
            observaciones="Observación privada",
        )
        registrar_aviso_infonavit(
            credito=credito, usuario=self.usuario,
            datos={
                "tipo": AvisoInfonavit.Tipo.RETENCION,
                "fecha_aviso": date(2026, 10, 1),
                "fecha_inicio_aplicacion": date(2026, 10, 1),
                "archivo": "recursos_humanos/infonavit/avisos/prueba.pdf",
                "cuota_aviso": "2000.00", "periodicidad": "QUINCENAL",
                "numero_descuentos": 2, "descuento_quincenal": "1000.00",
                "observaciones": "Dato que no debe auditarse",
            },
        )
        eventos = EventoOperativo.objects.filter(
            accion__in={
                "CREDITO_INFONAVIT_DECLARADO", "CREDITO_INFONAVIT_VERIFICADO",
                "AVISO_INFONAVIT_REGISTRADO",
            }
        )
        self.assertEqual(eventos.count(), 3)
        serializado = " ".join(
            str(evento.antes) + str(evento.despues) + str(evento.metadatos)
            + str(evento.referencias) for evento in eventos
        )
        self.assertNotIn("CREDITO-SECRETO-123", serializado)
        self.assertNotIn("2000.00", serializado)
        self.assertNotIn("1000.00", serializado)
        self.assertNotIn("Observación privada", serializado)

    def test_fallo_de_auditoria_revierte_verificacion_infonavit(self):
        self.trabajador.tiene_credito_infonavit = True
        self.trabajador.numero_credito_infonavit = "CREDITO-ROLLBACK"
        self.trabajador.save(update_fields=[
            "tiene_credito_infonavit", "numero_credito_infonavit"
        ])
        credito, _ = sincronizar_declaracion_trabajador(self.trabajador)
        with patch(
            "apps.recursos_humanos.services.infonavit_service.registrar_evento_rrhh",
            side_effect=RuntimeError("auditoría indisponible"),
        ), self.assertRaises(RuntimeError):
            verificar_credito_infonavit(
                credito=credito, numero_credito="CREDITO-ROLLBACK",
                fecha_verificacion=date(2026, 10, 1), usuario=self.usuario,
            )
        credito.refresh_from_db()
        self.assertFalse(credito.verificado_portal)
        self.assertEqual(credito.estado, CreditoInfonavit.Estado.DECLARADO)
