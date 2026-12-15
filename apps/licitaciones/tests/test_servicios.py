from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import close_old_connections, connections, connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from apps.direccion.models import Empresa
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema
from ..models import (AutorizacionParticipacionLicitacion, ConfiguracionEmpresaLicitacion,
                      DependenciaLicitacion, ExpedienteLicitacion, SerieFolioLicitacion)
from ..services.empresas import empresa_predeterminada, empresas_disponibles
from ..services.expedientes import crear_expediente, editar_expediente
from ..services.autorizaciones import solicitar_participacion, resolver_participacion


def datos_base():
    empresa = Empresa.objects.create(nombre_comercial="LIC-C-EMPRESA", razon_social="Empresa ensayo")
    ConfiguracionEmpresaLicitacion.objects.filter(predeterminada=True).update(predeterminada=False)
    ConfiguracionEmpresaLicitacion.objects.create(empresa=empresa, habilitada=True, predeterminada=True)
    dep = DependenciaLicitacion.objects.create(nombre="Dependencia de prueba")
    lic, _ = ModuloSistema.objects.update_or_create(clave="LICITACIONES", defaults={"nombre":"Licitaciones", "activo":True})
    direccion, _ = ModuloSistema.objects.update_or_create(clave="DIRECCION", defaults={"nombre":"Dirección", "activo":True})
    def usuario(nombre, area, modulo, permisos):
        rol, _ = RolSistema.objects.get_or_create(clave=f"TEST_LIC_C_{nombre.upper()}", defaults={
            "nombre":nombre, "area":area, "jerarquia":"JEFE_AREA", "activo":True})
        user = get_user_model().objects.create_user(username=f"lic_c_{nombre}")
        PerfilUsuarioSistema.objects.update_or_create(usuario=user, defaults={"rol":rol,"empresa":empresa,"activo":True})
        PermisoRolModulo.objects.update_or_create(rol=rol, modulo=modulo, defaults=permisos)
        return user
    jefe = usuario("jefe", "LICITACIONES", lic, dict(puede_ver=True, puede_crear=True, puede_editar=True, puede_enviar=True, puede_autorizar=True))
    director = usuario("director", "DIRECCION", direccion, dict(puede_ver=True, puede_autorizar=True))
    lector = usuario("lector", "LICITACIONES", lic, dict(puede_ver=True))
    return empresa, dep, jefe, director, lector


def crear(empresa, dep, user, /, **datos):
    campos = dict(objeto="Adquisición de equipo", origen="CONVOCATORIA_PUBLICA")
    campos.update(datos)
    return crear_expediente(usuario=user, empresa_id=empresa.pk, dependencia_id=dep.pk, datos=campos)


class ServiciosLicitacionesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa, cls.dep, cls.jefe, cls.director, cls.lector = datos_base()

    def crear(self, **datos):
        return crear(self.empresa, self.dep, self.jefe, **datos)

    def enviar(self, expediente, justificacion="Capacidad técnica disponible"):
        return solicitar_participacion(usuario=self.jefe, expediente_id=expediente.pk,
            version_esperada=expediente.version, justificacion=justificacion)

    def resolver(self, expediente, solicitud, **kwargs):
        datos = dict(usuario=self.director, expediente_id=expediente.pk, solicitud_id=solicitud.pk,
                     version_esperada=expediente.version + 1, autorizada=True, motivo="Procede")
        datos.update(kwargs)
        return resolver_participacion(**datos)

    def test_empresa_predeterminada(self):
        self.assertEqual(empresa_predeterminada(usuario=self.jefe), self.empresa)
        self.assertIn(self.empresa, empresas_disponibles(usuario=self.jefe))

    def test_folios_anuales_globales(self):
        a = self.crear()
        otra = Empresa.objects.create(nombre_comercial="LIC-C-OTRA", razon_social="Otra")
        ConfiguracionEmpresaLicitacion.objects.create(empresa=otra, habilitada=True)
        b = crear(otra, self.dep, self.jefe, origen="INVITACION_DIRECTA")
        prefijo = f"LIC-{timezone.localdate().year}-"
        self.assertEqual([a.folio, b.folio], [prefijo+"0001", prefijo+"0002"])
        self.assertEqual(b.empresa, otra)

    def test_folio_no_reutilizado_tras_baja_externa(self):
        a = self.crear()
        a.delete()  # Simula una baja externa; los servicios no ofrecen borrado.
        self.assertTrue(self.crear().folio.endswith("-0002"))

    def test_folio_rollback_si_datos_invalidos(self):
        with self.assertRaises(ValidationError):
            self.crear(objeto="  ")
        self.assertFalse(SerieFolioLicitacion.objects.exists())
        self.assertTrue(self.crear().folio.endswith("-0001"))

    def test_folio_reinicio_anual(self):
        from datetime import date
        with patch("apps.licitaciones.services.folios.timezone.localdate", return_value=date(2026,12,31)):
            self.assertEqual(self.crear().folio,"LIC-2026-0001")
        with patch("apps.licitaciones.services.folios.timezone.localdate", return_value=date(2027,1,1)):
            self.assertEqual(self.crear().folio,"LIC-2027-0001")

    def test_no_crea_sin_permiso(self):
        with self.assertRaises(PermissionDenied):
            crear(self.empresa,self.dep,self.lector)
        self.assertFalse(ExpedienteLicitacion.objects.exists())

    def test_empresa_no_habilitada(self):
        ConfiguracionEmpresaLicitacion.objects.filter(empresa=self.empresa).update(habilitada=False,predeterminada=False)
        with self.assertRaises(ValidationError):
            self.crear()

    def test_origen_invalido(self):
        with self.assertRaises(ValidationError):
            self.crear(origen="OTRO")

    def test_no_inyectar_estado_o_folio(self):
        for campo in ("estado", "folio", "empresa", "version", "creado_por"):
            with self.assertRaises(ValidationError):
                self.crear(**{campo:"manipulado"})

    def test_edicion_y_version_obsoleta(self):
        a = self.crear()
        b = editar_expediente(usuario=self.jefe, expediente_id=a.pk, version_esperada=1,
            datos={"objeto":"Nuevo alcance"}, responsable_id=self.lector.pk)
        self.assertEqual((b.objeto,b.version,b.responsable_id,b.folio),("Nuevo alcance",2,self.lector.pk,a.folio))
        with self.assertRaises(ValidationError):
            editar_expediente(usuario=self.jefe, expediente_id=a.pk, version_esperada=1, datos={"objeto":"Obsoleto"})

    def test_responsable_no_autorizado(self):
        a = self.crear()
        with self.assertRaises(ValidationError):
            editar_expediente(usuario=self.jefe, expediente_id=a.pk, version_esperada=1,
                datos={}, responsable_id=self.director.pk)

    def test_envio_y_snapshot(self):
        a = self.crear()
        s = self.enviar(a)
        a.refresh_from_db()
        self.assertEqual(a.estado,a.Estado.PENDIENTE_AUTORIZACION)
        self.assertEqual(a.version,2)
        self.assertEqual(s.snapshot["folio"],a.folio)
        self.assertEqual(s.snapshot["version"],1)
        self.assertEqual(s.solicitado_por,self.jefe)
        with self.assertRaises(ValidationError):
            self.enviar(a)
        with self.assertRaises(ValidationError):
            editar_expediente(usuario=self.jefe, expediente_id=a.pk, version_esperada=2, datos={"objeto":"Alterado"})

    def test_envio_sin_permiso_y_sin_justificacion(self):
        a = self.crear()
        with self.assertRaises(PermissionDenied):
            solicitar_participacion(usuario=self.lector,expediente_id=a.pk,version_esperada=1,justificacion="X")
        with self.assertRaises(ValidationError):
            self.enviar(a," ")
        self.assertFalse(a.autorizaciones.exists())

    def test_solo_direccion_resuelve(self):
        a = self.crear(); s = self.enviar(a)
        with self.assertRaises(PermissionDenied):
            self.resolver(a,s,usuario=self.jefe)
        s.refresh_from_db()
        self.assertEqual(s.estado,s.Estado.PENDIENTE)

    def test_autorizacion_atomica(self):
        a = self.crear(); s = self.enviar(a)
        res = self.resolver(a,s)
        a.refresh_from_db()
        self.assertEqual(a.estado,a.Estado.EN_PREPARACION)
        self.assertEqual(a.version,3)
        self.assertEqual(res.estado,res.Estado.AUTORIZADA)
        self.assertEqual(res.resuelto_por,self.director)
        self.assertEqual(res.snapshot,s.snapshot)
        with self.assertRaises(ValidationError):
            self.resolver(a,s,version_esperada=3)

    def test_rechazo_historico(self):
        a = self.crear(); s = self.enviar(a)
        res = self.resolver(a,s,autorizada=False,motivo="Sin capacidad")
        a.refresh_from_db()
        self.assertEqual(a.estado,a.Estado.NO_PARTICIPA)
        self.assertEqual(res.estado,res.Estado.RECHAZADA)
        with self.assertRaises(ValidationError):
            self.enviar(a)
        self.assertEqual(a.autorizaciones.count(),1)

    def test_resolucion_sin_motivo_no_modifica(self):
        a = self.crear(); s = self.enviar(a)
        with self.assertRaises(ValidationError):
            self.resolver(a,s,motivo="  ")
        a.refresh_from_db(); s.refresh_from_db()
        self.assertEqual(a.estado,a.Estado.PENDIENTE_AUTORIZACION)
        self.assertEqual(s.estado,s.Estado.PENDIENTE)

    def test_solicitud_de_otro_expediente(self):
        a = self.crear(); b = self.crear(); self.enviar(a); s = self.enviar(b)
        with self.assertRaises(ValidationError):
            self.resolver(a,s)


class ConcurrenciaFoliosTests(TransactionTestCase):
    def test_dos_altas_simultaneas_mariadb(self):
        if connection.vendor != "mysql":
            self.skipTest("Se verifica el bloqueo de filas sobre MariaDB.")
        empresa, dep, jefe, _, _ = datos_base()
        barrera = Barrier(2,timeout=20)
        def alta():
            close_old_connections()
            try:
                actor = get_user_model().objects.get(pk=jefe.pk)
                barrera.wait()
                return crear(empresa, dep, actor).folio
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futuros = [pool.submit(alta) for _ in range(2)]
            folios = sorted(f.result(timeout=45) for f in futuros)
        prefijo = f"LIC-{timezone.localdate().year}-"
        self.assertEqual(folios,[prefijo+"0001",prefijo+"0002"])
        self.assertEqual(ExpedienteLicitacion.objects.count(),2)
        self.assertEqual(SerieFolioLicitacion.objects.get().ultimo_consecutivo,2)
