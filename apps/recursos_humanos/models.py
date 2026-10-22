#apps/recursos_humanos/models.py
from decimal import Decimal, InvalidOperation
import uuid

from django.db import models, transaction
from django.db.models.functions import Upper, Trim
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import MinValueValidator
from django.utils import timezone
from django.conf import settings
from apps.direccion.models import Empresa
from datetime import time, timedelta
from dateutil.relativedelta import relativedelta


class Area(models.Model):
    nombre = models.CharField(max_length=120, unique=True)
    descripcion = models.TextField(blank=True, null=True)
    activa = models.BooleanField(default=True)

    area_sistema = models.CharField(
        max_length=40,
        blank=True,
        null=True,
        verbose_name='Área en SiPREs',
        help_text='Código del área utilizado para determinar el rol del usuario.',
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Área'
        verbose_name_plural = 'Áreas'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Puesto(models.Model):
    nombre = models.CharField(max_length=120, unique=True)
    descripcion = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    jerarquia_sistema = models.CharField(
        max_length=40,
        blank=True,
        null=True,
        verbose_name='Jerarquía en SiPREs',
        help_text='Jerarquía utilizada para determinar el rol del usuario.',
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Puesto'
        verbose_name_plural = 'Puestos'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

class Trabajador(models.Model):

    class EstadoExpediente(models.TextChoices):
        COMPLETO = 'COMPLETO', 'Completo'
        PENDIENTE = 'PENDIENTE', 'Pendiente de información'

    class Sexo(models.TextChoices):
        MASCULINO = 'MASCULINO', 'Masculino'
        FEMENINO = 'FEMENINO', 'Femenino'
        OTRO = 'OTRO', 'Otro'

    class EstadoCivil(models.TextChoices):
        SOLTERO = 'SOLTERO', 'Soltero/a'
        CASADO = 'CASADO', 'Casado/a'
        UNION_LIBRE = 'UNION_LIBRE', 'Unión libre'
        DIVORCIADO = 'DIVORCIADO', 'Divorciado/a'
        VIUDO = 'VIUDO', 'Viudo/a'
        OTRO = 'OTRO', 'Otro'

    class EstadoLaboral(models.TextChoices):
        REGISTRADO = 'REGISTRADO', 'Registrado'
        EN_PRUEBA = 'EN_PRUEBA', 'En periodo de prueba'
        ACTIVO = 'ACTIVO', 'Activo'
        BAJA = 'BAJA', 'Baja'
        FINIQUITADO = 'FINIQUITADO', 'Finiquitado'

    class EstadoCartilla(models.TextChoices):
        NO_APLICA = 'NO_APLICA', 'No aplica'
        PENDIENTE = 'PENDIENTE', 'Pendiente'
        PRESENTADA = 'PRESENTADA', 'Presentada'
        LIBERADA = 'LIBERADA', 'Liberada'
        NO_PRESENTADA = 'NO_PRESENTADA', 'No presentada'


    # Datos personales
    nombre = models.CharField(max_length=120)
    apellido_paterno = models.CharField(max_length=120)
    apellido_materno = models.CharField(max_length=120, blank=True, null=True)
    fecha_nacimiento = models.DateField(blank=True, null=True)
    nacionalidad = models.CharField(max_length=80, default='Mexicana')
    sexo = models.CharField(max_length=20, choices=Sexo.choices)
    estado_civil = models.CharField(
        max_length=30,
        choices=EstadoCivil.choices,
        blank=True,
        null=True
    )



    curp = models.CharField(max_length=18, db_index=True, blank=True, null=True)
    rfc = models.CharField(max_length=13, db_index=True, blank=True, null=True)
    # MariaDB no admite índices únicos parciales. NULL libera la identidad
    # exclusivamente para registros históricos cerrados e inactivos.
    curp_vigente = models.GeneratedField(
        expression=models.Case(
            models.When(activo=False, estado_laboral__in=["BAJA", "FINIQUITADO"], then=models.Value(None)),
            default=Upper(Trim("curp")),
        ), output_field=models.CharField(max_length=18), max_length=18, db_persist=True,
        null=True, unique=True,
    )
    rfc_vigente = models.GeneratedField(
        expression=models.Case(
            models.When(activo=False, estado_laboral__in=["BAJA", "FINIQUITADO"], then=models.Value(None)),
            default=Upper(Trim("rfc")),
        ), output_field=models.CharField(max_length=13), max_length=13, db_persist=True,
        null=True, unique=True,
    )
    ingreso_anterior = models.ForeignKey(
        "self", null=True, blank=True, editable=False, on_delete=models.PROTECT,
        related_name="reingresos", verbose_name="Ingreso anterior",
    )
    nss = models.CharField(
        max_length=15,
        verbose_name='Número de Seguridad Social',
        blank=True,
        null=True
    )
    fecha_alta_imss = models.DateField(
        blank=True, null=True, verbose_name='Fecha de alta ante el IMSS'
    )

    telefono = models.CharField(max_length=20, blank=True, null=True)
    correo = models.EmailField(blank=True, null=True)
    domicilio = models.TextField(blank=True, null=True)
    foto = models.ImageField(
        upload_to='recursos_humanos/trabajadores/fotos/',
        blank=True,
        null=True,
        verbose_name='Fotografía del trabajador',
    )

    conyuge_hijos = models.TextField(
        blank=True,
        null=True,
        help_text='Nombre del cónyuge e hijos, si aplica.'
    )

    # Beneficiario
    beneficiario_nombre = models.CharField(max_length=180, blank=True, null=True)
    beneficiario_parentesco = models.CharField(max_length=80, blank=True, null=True)

    # Cartilla militar
    estado_cartilla_militar = models.CharField(
        max_length=30,
        choices=EstadoCartilla.choices,
        default=EstadoCartilla.NO_APLICA
    )
    numero_cartilla_militar = models.CharField(max_length=80, blank=True, null=True)

    # Datos laborales
    empresa = models.ForeignKey(
        Empresa,
        on_delete=models.PROTECT,
        related_name='trabajadores',
        blank=True,
        null=True,
        verbose_name='Empresa'
    )
    area = models.ForeignKey(
        Area,
        on_delete=models.PROTECT,
        related_name='trabajadores'
    )
    puesto = models.ForeignKey(
        Puesto,
        on_delete=models.PROTECT,
        related_name='trabajadores'
    )
    tiene_licencia_conducir = models.BooleanField(
        default=False,
        verbose_name='Cuenta con licencia de conducir vigente',
    )
    puede_realizar_instalaciones = models.BooleanField(
        default=False,
        verbose_name="Puede realizar instalaciones",
        help_text="Capacidad operativa confirmada por GDS; no concede permisos del sistema.",
    )
    horario_laboral = models.ForeignKey(
        'HorarioLaboral',
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='trabajadores',
        verbose_name='Horario laboral'
    )
    id_biometrico = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        unique=True,
        verbose_name='ID biométrico',
        help_text='Identificador del trabajador en el reloj checador o biométrico.'
    )
    fecha_baja = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha de baja'
    )
    fecha_ingreso = models.DateField(default=timezone.now)
    lugar_trabajo = models.CharField(max_length=180, blank=True, null=True)
    jornada_horas = models.CharField(
        max_length=120,
        blank=True,
        null=True,
        help_text='Ejemplo: 8 horas diarias de lunes a sábado.'
    )
    salario_real_diario = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='Salario real diario',
        blank=True,
        null=True,
    )

    estado_laboral = models.CharField(
        max_length=30,
        choices=EstadoLaboral.choices,
        default=EstadoLaboral.ACTIVO
    )
    usuario = models.OneToOneField(
    settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='trabajador_profile',
        verbose_name='Usuario del sistema'
    )


    # INFONAVIT
    tiene_credito_infonavit = models.BooleanField(default=False)
    numero_credito_infonavit = models.CharField(max_length=80, blank=True, null=True)
    descuento_infonavit = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True
    )

    # Control
    activo = models.BooleanField(default=True)
    observaciones = models.TextField(blank=True, null=True)
    estado_expediente = models.CharField(
        max_length=20,
        choices=EstadoExpediente.choices,
        default=EstadoExpediente.COMPLETO,
        db_index=True,
        editable=False,
    )
    informacion_pendiente = models.JSONField(default=dict, blank=True, editable=False)
    clave_importacion = models.CharField(
        max_length=64, unique=True, blank=True, null=True, editable=False
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Trabajador'
        verbose_name_plural = 'Trabajadores'
        ordering = ['apellido_paterno', 'apellido_materno', 'nombre']

    def __str__(self):
        return self.nombre_completo

    @property
    def nombre_completo(self):
        partes = [
            self.nombre,
            self.apellido_paterno,
            self.apellido_materno or ''
        ]
        return ' '.join(parte for parte in partes if parte).strip()

    @property
    def edad(self):
        if not self.fecha_nacimiento:
            return None

        hoy = timezone.now().date()
        return (
            hoy.year
            - self.fecha_nacimiento.year
            - ((hoy.month, hoy.day) < (self.fecha_nacimiento.month, self.fecha_nacimiento.day))
        )

    @property
    def antiguedad_texto(self):
        from .utils import calcular_antiguedad

        return calcular_antiguedad(self.fecha_ingreso)

    @property
    def tiene_infonavit_texto(self):
        return 'sí' if self.tiene_credito_infonavit else 'no'

    @property
    def informacion_pendiente_activa(self):
        return {
            clave: detalle
            for clave, detalle in (self.informacion_pendiente or {}).items()
            if isinstance(detalle, dict) and detalle.get('estado') == 'PENDIENTE'
        }

    def _dato_pendiente(self, clave):
        detalle = (self.informacion_pendiente or {}).get(clave, {})
        return isinstance(detalle, dict) and detalle.get('estado') == 'PENDIENTE'

    def actualizar_estado_expediente(self):
        informacion = dict(self.informacion_pendiente or {})
        try:
            salario_confirmado = (
                self.salario_real_diario is not None
                and Decimal(str(self.salario_real_diario)) > 0
            )
        except (InvalidOperation, TypeError, ValueError):
            salario_confirmado = False
        validaciones = {
            'curp': bool(self.curp and len(self.curp.strip()) == 18),
            'rfc': bool(self.rfc and len(self.rfc.strip()) in (12, 13)),
            'nss': bool(self.nss and self.nss.isdigit() and len(self.nss) == 11),
            'fecha_alta_imss': self.fecha_alta_imss is not None,
            'salario_real_diario': salario_confirmado,
            'estado_cartilla_militar': (
                self.sexo != self.Sexo.MASCULINO
                or self.estado_cartilla_militar
                not in {self.EstadoCartilla.NO_APLICA, self.EstadoCartilla.PENDIENTE}
            ),
            'numero_credito_infonavit': (
                not self.tiene_credito_infonavit or bool(self.numero_credito_infonavit)
            ),
            'correo': bool((self.correo or '').strip()),
        }
        for clave, detalle in informacion.items():
            if (
                isinstance(detalle, dict)
                and detalle.get('estado') == 'PENDIENTE'
                and validaciones.get(clave, False)
            ):
                detalle = dict(detalle)
                detalle['estado'] = 'RESUELTO'
                detalle['resuelto_en'] = timezone.now().isoformat()
                informacion[clave] = detalle
        self.informacion_pendiente = informacion
        faltan_basicos = not self.curp or not self.rfc or self.salario_real_diario is None
        self.estado_expediente = (
            self.EstadoExpediente.PENDIENTE
            if faltan_basicos or any(
                isinstance(detalle, dict) and detalle.get('estado') == 'PENDIENTE'
                for detalle in informacion.values()
            )
            else self.EstadoExpediente.COMPLETO
        )

    @property
    def es_chofer_operativo(self):
        area_sistema = (
            self.area.area_sistema
            if self.area_id and self.area
            else None
        )

        jerarquia_sistema = (
            self.puesto.jerarquia_sistema
            if self.puesto_id and self.puesto
            else None
        )

        return (
            area_sistema == 'CHOFERES'
            and jerarquia_sistema == 'OPERATIVO_AREA'
        )

    def clean(self):
        errores = {}

        if self.salario_real_diario is not None and self.salario_real_diario <= 0:
            errores['salario_real_diario'] = 'El salario real diario debe ser mayor que cero.'

        if self.curp:
            self.curp = self.curp.upper().strip()
            if len(self.curp) != 18:
                errores['curp'] = 'La CURP debe tener 18 caracteres.'

        if self.rfc:
            self.rfc = self.rfc.upper().strip()
            if len(self.rfc) not in [12, 13]:
                errores['rfc'] = 'El RFC debe tener 12 o 13 caracteres.'

        historico = not self.activo and self.estado_laboral in ("BAJA", "FINIQUITADO")
        if not historico:
            otros = type(self).objects.exclude(pk=self.pk).exclude(
                activo=False, estado_laboral__in=["BAJA", "FINIQUITADO"]
            )
            for campo in ("curp", "rfc"):
                if getattr(self, campo) and otros.filter(**{campo + "__iexact": getattr(self, campo)}).exists():
                    errores[campo] = "Ya existe un trabajador vigente con esta identidad. No se permite otra alta."
        if self.pk:
            anterior = type(self).objects.filter(pk=self.pk).values("activo", "estado_laboral").first()
            if anterior and not anterior["activo"] and anterior["estado_laboral"] in ("BAJA", "FINIQUITADO") and not historico:
                errores["estado_laboral"] = "El registro histórico no se reactiva. Registra un nuevo ingreso."

        if self.ingreso_anterior_id:
            anterior = self.ingreso_anterior
            if anterior.pk == self.pk or anterior.activo or anterior.estado_laboral not in ("BAJA", "FINIQUITADO"):
                errores["__all__"] = "El ingreso anterior debe estar dado de baja o finiquitado e inactivo."
            elif anterior.curp != self.curp or anterior.rfc != self.rfc:
                errores["__all__"] = "La CURP y el RFC deben coincidir con el ingreso anterior."
            elif anterior.fecha_baja and self.fecha_ingreso:
                fecha_ingreso = self.fecha_ingreso.date() if hasattr(self.fecha_ingreso, "date") else self.fecha_ingreso
                if fecha_ingreso < anterior.fecha_baja:
                    errores["fecha_ingreso"] = "El nuevo ingreso no puede ser anterior a la baja previa."

        if self.sexo == self.Sexo.MASCULINO:
            if self.estado_cartilla_militar == self.EstadoCartilla.NO_APLICA:
                errores['estado_cartilla_militar'] = (
                    'La cartilla militar debe indicarse para trabajadores masculinos.'
                )
        else:
            self.estado_cartilla_militar = self.EstadoCartilla.NO_APLICA
            self.numero_cartilla_militar = None

        if (
            self.tiene_credito_infonavit
            and not self.numero_credito_infonavit
            and not self._dato_pendiente('numero_credito_infonavit')
        ):
            errores['numero_credito_infonavit'] = (
                'Debe capturar el número de crédito INFONAVIT.'
            )
        elif not self.tiene_credito_infonavit:
            self.numero_credito_infonavit = None
            self.descuento_infonavit = None

        if self.descuento_infonavit is not None and self.descuento_infonavit <= 0:
            errores['descuento_infonavit'] = 'El descuento INFONAVIT debe ser mayor que cero.'

        if self.es_chofer_operativo and not self.tiene_licencia_conducir:
            errores['tiene_licencia_conducir'] = (
                'Para personal con funciones de chofer es obligatorio '
                'manifestar que cuenta con licencia de conducir vigente.'
            )

        if errores:
            raise ValidationError(errores)

    def validate_unique(self, exclude=None):
        # Valores calculados por la BD: no existen antes del primer INSERT.
        super().validate_unique(exclude=set(exclude or ()) | {"curp_vigente", "rfc_vigente"})

    def save(self, *args, **kwargs):
        self.actualizar_estado_expediente()
        if kwargs.get('update_fields') is not None:
            kwargs['update_fields'] = set(kwargs['update_fields']) | {
                'estado_expediente', 'informacion_pendiente',
            }
        self.full_clean()
        super().save(*args, **kwargs)


class PersonalExterno(models.Model):
    class Estado(models.TextChoices):
        ACTIVO = "ACTIVO", "Activo"
        SUSPENDIDO = "SUSPENDIDO", "Suspendido"
        FINALIZADO = "FINALIZADO", "Finalizado"

    class EstadoExpediente(models.TextChoices):
        COMPLETO = "COMPLETO", "Completo"
        PENDIENTE = "PENDIENTE", "Pendiente de información"

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="personal_externo",
    )
    empresa = models.ForeignKey(
        Empresa, on_delete=models.PROTECT, related_name="personal_externo"
    )
    area = models.ForeignKey(
        Area, on_delete=models.PROTECT, related_name="personal_externo"
    )
    supervisor_trabajador_legacy = models.ForeignKey(
        Trabajador, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="externos_supervisados_legacy", editable=False,
    )
    supervisor_interno = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="personal_externo_supervisado",
    )
    nombre = models.CharField(max_length=120)
    apellido_paterno = models.CharField(max_length=120, blank=True)
    apellido_materno = models.CharField(max_length=120, blank=True)
    correo = models.EmailField(blank=True)
    telefono = models.CharField(max_length=30, blank=True)
    curp = models.CharField(max_length=18, blank=True)
    rfc = models.CharField(max_length=13, blank=True)
    modalidad = models.CharField(max_length=120)
    puesto = models.ForeignKey(
        Puesto, on_delete=models.PROTECT, related_name="personal_externo",
        blank=True, null=True,
    )
    institucion_educativa = models.CharField(max_length=180, blank=True)
    carrera = models.CharField(max_length=180, blank=True)
    fecha_inicio = models.DateField()
    fecha_termino = models.DateField(blank=True, null=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.ACTIVO)
    observaciones = models.TextField(blank=True)
    estado_expediente = models.CharField(
        max_length=20, choices=EstadoExpediente.choices,
        default=EstadoExpediente.PENDIENTE, editable=False,
    )
    informacion_pendiente = models.JSONField(default=dict, blank=True, editable=False)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="personal_externo_creado",
    )
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="personal_externo_actualizado",
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-fecha_inicio", "apellido_paterno", "apellido_materno", "nombre", "pk")
        verbose_name = "Personal externo"
        verbose_name_plural = "Personal externo"

    @property
    def nombre_completo(self):
        return " ".join(filter(None, (
            self.nombre, self.apellido_paterno, self.apellido_materno,
        )))

    @property
    def supervisor_nombre(self):
        if self.supervisor_interno_id:
            return self.supervisor_interno.get_full_name().strip() or self.supervisor_interno.get_username()
        if self.supervisor_trabajador_legacy_id:
            return self.supervisor_trabajador_legacy.nombre_completo
        return "No asignado"

    def clean(self):
        errores = {}
        self.modalidad = " ".join((self.modalidad or "").split())
        if not self.modalidad:
            errores["modalidad"] = "Indica la modalidad de colaboración."
        if self.puesto_id and not self.puesto.activo:
            errores["puesto"] = "Selecciona un puesto institucional activo."
        if self.fecha_termino and self.fecha_inicio and self.fecha_termino < self.fecha_inicio:
            errores["fecha_termino"] = "La fecha de término no puede ser anterior al inicio."
        if self.estado == self.Estado.FINALIZADO and not self.fecha_termino:
            errores["fecha_termino"] = "Indica la fecha de término al finalizar la estancia."
        if self.supervisor_interno_id:
            supervisor = self.supervisor_interno
            perfil = getattr(supervisor, "perfil_sistema", None)
            autorizado = bool(
                supervisor.is_active and perfil and perfil.activo
                and (
                    perfil.tiene_permiso("DIRECCION", "ver")
                    or perfil.tiene_permiso("RRHH", "editar")
                )
            )
            if not autorizado:
                errores["supervisor_interno"] = "Selecciona un usuario activo autorizado para supervisar."
            empresa_supervisor_id = None
            if perfil:
                empresa_supervisor_id = perfil.empresa_id
                if not empresa_supervisor_id and perfil.trabajador_id:
                    empresa_supervisor_id = perfil.trabajador.empresa_id
            if empresa_supervisor_id != self.empresa_id:
                errores["supervisor_interno"] = "El supervisor debe pertenecer a la misma empresa."
        if self.supervisor_interno_id and self.supervisor_trabajador_legacy_id:
            errores["supervisor_interno"] = "El supervisor no puede quedar vinculado de dos formas."
        if self.usuario_id:
            if hasattr(self.usuario, "trabajador_profile"):
                errores["usuario"] = "La cuenta ya está vinculada con un trabajador."
            perfil = getattr(self.usuario, "perfil_sistema", None)
            if perfil and perfil.trabajador_id:
                errores["usuario"] = "La cuenta ya está vinculada con un trabajador."
            otro = type(self).objects.filter(usuario_id=self.usuario_id).exclude(pk=self.pk)
            if otro.exists():
                errores["usuario"] = "La cuenta ya está vinculada con otra persona externa."
        if self.curp:
            self.curp = self.curp.strip().upper()
            if len(self.curp) != 18:
                errores["curp"] = "La CURP debe tener 18 caracteres cuando se captura."
        if self.rfc:
            self.rfc = self.rfc.strip().upper()
            if len(self.rfc) not in (12, 13):
                errores["rfc"] = "El RFC debe tener 12 o 13 caracteres cuando se captura."
        if errores:
            raise ValidationError(errores)

    def actualizar_estado_expediente(self):
        campos = {
            "apellido_paterno": self.apellido_paterno,
            "curp": self.curp,
            "rfc": self.rfc,
        }
        pendientes = sorted(clave for clave, valor in campos.items() if not valor)
        self.informacion_pendiente = {"campos": pendientes}
        self.estado_expediente = (
            self.EstadoExpediente.PENDIENTE if pendientes
            else self.EstadoExpediente.COMPLETO
        )

    def save(self, *args, **kwargs):
        self.actualizar_estado_expediente()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {
                "estado_expediente", "informacion_pendiente",
            }
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre_completo


class PersonaOperativa(models.Model):
    """Identidad común para relaciones operativas, no laborales.

    No sustituye a ``Trabajador`` ni a ``PersonalExterno``. Únicamente ofrece
    una referencia estable para que, en etapas posteriores, otros módulos
    puedan relacionar a una persona sin inferir su tipo de contratación.
    """

    clave = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    trabajador = models.OneToOneField(
        Trabajador,
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="identidad_operativa",
    )
    personal_externo = models.OneToOneField(
        PersonalExterno,
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="identidad_operativa",
    )
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="persona_operativa",
    )
    vinculada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="personas_operativas_vinculadas",
        editable=False,
    )
    vinculacion_multiple_confirmada = models.BooleanField(
        default=False,
        editable=False,
        help_text=(
            "Indica que la correspondencia entre el expediente laboral y el "
            "expediente externo fue revisada expresamente."
        ),
    )
    vinculacion_confirmada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="vinculaciones_persona_operativa_confirmadas",
        editable=False,
    )
    fecha_confirmacion_vinculacion = models.DateTimeField(
        blank=True,
        null=True,
        editable=False,
    )
    metadatos_vinculacion = models.JSONField(
        default=dict,
        blank=True,
        editable=False,
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Persona operativa"
        verbose_name_plural = "Personas operativas"
        ordering = ("pk",)
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(trabajador__isnull=False)
                    | models.Q(personal_externo__isnull=False)
                ),
                name="rrhh_persona_operativa_con_origen",
            ),
        ]

    @staticmethod
    def _usuario_trabajador(trabajador):
        if not trabajador:
            return None
        ids = set()
        if trabajador.usuario_id:
            ids.add(trabajador.usuario_id)
        try:
            perfil = trabajador.perfil_sistema
        except ObjectDoesNotExist:
            perfil = None
        if perfil and perfil.usuario_id:
            ids.add(perfil.usuario_id)
        if len(ids) > 1:
            raise ValidationError(
                {"trabajador": "El trabajador tiene vinculaciones de usuario inconsistentes."}
            )
        return next(iter(ids), None)

    def clean(self):
        super().clean()
        errores = {}
        if not self.trabajador_id and not self.personal_externo_id:
            errores["__all__"] = "La identidad requiere un trabajador o personal externo."

        ambos_origenes = bool(self.trabajador_id and self.personal_externo_id)
        if ambos_origenes:
            if not self.vinculacion_multiple_confirmada:
                errores["vinculacion_multiple_confirmada"] = (
                    "La vinculación de ambos expedientes requiere confirmación explícita."
                )
            if not self.vinculacion_confirmada_por_id:
                errores["vinculacion_confirmada_por"] = (
                    "Registra quién confirmó la identidad compartida."
                )
            if not self.vinculada_por_id:
                errores["vinculada_por"] = (
                    "Registra quién creó la vinculación de expedientes."
                )
            if not self.fecha_confirmacion_vinculacion:
                errores["fecha_confirmacion_vinculacion"] = (
                    "Registra cuándo se confirmó la identidad compartida."
                )
        elif (
            self.vinculacion_multiple_confirmada
            or self.vinculacion_confirmada_por_id
            or self.fecha_confirmacion_vinculacion
        ):
            errores["vinculacion_multiple_confirmada"] = (
                "La confirmación múltiple solo aplica cuando existen ambos expedientes."
            )

        usuarios_origen = set()
        if self.trabajador_id:
            try:
                usuario_trabajador_id = self._usuario_trabajador(self.trabajador)
                if usuario_trabajador_id:
                    usuarios_origen.add(usuario_trabajador_id)
            except ValidationError as exc:
                errores.update(exc.message_dict)
        if self.personal_externo_id and self.personal_externo.usuario_id:
            usuarios_origen.add(self.personal_externo.usuario_id)
        if len(usuarios_origen) > 1:
            errores["usuario"] = (
                "Los expedientes de origen están vinculados con cuentas diferentes."
            )
        elif usuarios_origen:
            usuario_origen_id = next(iter(usuarios_origen))
            if not self.usuario_id:
                errores["usuario"] = (
                    "La identidad debe conservar la cuenta vinculada al expediente de origen."
                )
            elif self.usuario_id != usuario_origen_id:
                errores["usuario"] = (
                    "La cuenta no coincide con la vinculada al expediente de origen."
                )

        if not isinstance(self.metadatos_vinculacion, dict):
            errores["metadatos_vinculacion"] = "Los metadatos deben ser un objeto JSON."
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    @property
    def nombre_completo(self):
        if self.trabajador_id:
            return self.trabajador.nombre_completo
        return self.personal_externo.nombre_completo

    @property
    def origen_preferente(self):
        return self.trabajador if self.trabajador_id else self.personal_externo

    @property
    def empresa(self):
        return getattr(self.origen_preferente, "empresa", None)

    @property
    def area(self):
        return getattr(self.origen_preferente, "area", None)

    @property
    def puesto(self):
        return getattr(self.origen_preferente, "puesto", None)

    @property
    def domicilio(self):
        return getattr(self.origen_preferente, "domicilio", "") or ""

    @property
    def es_personal_externo(self):
        return bool(self.personal_externo_id and not self.trabajador_id)

    @property
    def selector_operativo(self):
        return f"persona:{self.pk}"

    def __str__(self):
        return self.nombre_completo

class PlantillaDocumento(models.Model):

    class TipoDocumento(models.TextChoices):
        CONTRATO_PRUEBA_30_DIAS = 'CONTRATO_PRUEBA_30_DIAS', 'Contrato prueba 30 días'
        CONTRATO_1_ANIO = 'CONTRATO_1_ANIO', 'Contrato 1 año'
        TIEMPO_INDETERMINADO = 'TIEMPO_INDETERMINADO', 'Contrato por tiempo indeterminado'
        TIEMPO_DETERMINADO = 'TIEMPO_DETERMINADO', 'Contrato por tiempo determinado'
        OBRA_DETERMINADA = 'OBRA_DETERMINADA', 'Contrato por obra determinada'
        TEMPORADA = 'TEMPORADA', 'Contrato por temporada'
        RESGUARDO = 'RESGUARDO', 'Resguardo'
        RESGUARDO_COLECTIVO = 'RESGUARDO_COLECTIVO', 'Resguardo colectivo'
        RESGUARDO_COLECTIVO_COMPARTIDO = ('RESGUARDO_COLECTIVO_COMPARTIDO', 'Resguardo colectivo de uso compartido')
        RESGUARDO_COLECTIVO_INDIVIDUAL = ('RESGUARDO_COLECTIVO_INDIVIDUAL', 'Resguardo colectivo de asignación individual')
        FINIQUITO = 'FINIQUITO', 'Finiquito'
        CARTA_VACACIONES = 'CARTA_VACACIONES', 'Carta de vacaciones'
        CONSTANCIA_LABORAL = 'CONSTANCIA_LABORAL', 'Constancia laboral'
        ACTA_ADMINISTRATIVA = 'ACTA_ADMINISTRATIVA', 'Acta administrativa'
        MEMORANDUM = 'MEMORANDUM', 'Memorándum'
        CARTA_RECOMENDACION = 'CARTA_RECOMENDACION', 'Carta de recomendación'
        RENUNCIA_VOLUNTARIA = 'RENUNCIA_VOLUNTARIA', 'Renuncia voluntaria'
        OTRO = 'OTRO', 'Otro'

    nombre = models.CharField(max_length=160)
    empresa = models.ForeignKey(
        Empresa,
        on_delete=models.PROTECT,
        related_name='plantillas_rrhh',
        verbose_name='Empresa',
    )
    tipo_documento = models.CharField(
        max_length=40,
        choices=TipoDocumento.choices
    )
    archivo = models.FileField(upload_to='recursos_humanos/plantillas/')
    descripcion = models.TextField(blank=True, null=True)

    activa = models.BooleanField(default=True)
    es_predeterminada = models.BooleanField(default=False)

    variables_detectadas = models.TextField(
        blank=True,
        null=True,
        help_text='Variables disponibles dentro de la plantilla.'
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Plantilla de documento'
        verbose_name_plural = 'Plantillas de documentos'
        ordering = ['tipo_documento', 'nombre']

    def __str__(self):
        return f'{self.empresa.nombre_comercial} - {self.nombre} - {self.get_tipo_documento_display()}'

    def clean(self):
        errores = {}

        if self.archivo:
            nombre_archivo = self.archivo.name.lower()
            if not nombre_archivo.endswith('.docx'):
                errores['archivo'] = 'Solo se permiten plantillas en formato .docx.'

        if self.es_predeterminada and self.empresa_id and self.tipo_documento:
            if not self.activa:
                errores['es_predeterminada'] = (
                    'Una plantilla predeterminada debe estar activa.'
                )
            duplicada = PlantillaDocumento.objects.filter(
                empresa_id=self.empresa_id,
                tipo_documento=self.tipo_documento,
                es_predeterminada=True,
            ).exclude(pk=self.pk).exists()
            if duplicada:
                errores['es_predeterminada'] = (
                    'Ya existe una plantilla predeterminada para esta empresa y tipo de documento.'
                )

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

class ContratoTrabajador(models.Model):

    class TipoContrato(models.TextChoices):
        PRUEBA_30_DIAS = 'PRUEBA_30_DIAS', 'Prueba 30 días'
        CONTRATO_1_ANIO = 'CONTRATO_1_ANIO', 'Contrato 1 año'

    class TipoRelacion(models.TextChoices):
        TIEMPO_INDETERMINADO = 'TIEMPO_INDETERMINADO', 'Tiempo indeterminado'
        TIEMPO_DETERMINADO = 'TIEMPO_DETERMINADO', 'Tiempo determinado'
        OBRA_DETERMINADA = 'OBRA_DETERMINADA', 'Obra determinada'
        TEMPORADA = 'TEMPORADA', 'Temporada'

    class TipoRegimenInicial(models.TextChoices):
        NINGUNO = 'NINGUNO', 'Ninguno'
        PRUEBA = 'PRUEBA', 'Periodo de prueba'
        CAPACITACION_INICIAL = 'CAPACITACION_INICIAL', 'Capacitación inicial'

    class EstadoContrato(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        GENERADO = 'GENERADO', 'Generado'
        DESCARGADO = 'DESCARGADO', 'Descargado'
        FIRMADO = 'FIRMADO', 'Firmado'
        ARCHIVADO = 'ARCHIVADO', 'Archivado'
        CANCELADO = 'CANCELADO', 'Cancelado'

    class TipoFirma(models.TextChoices):
        AUTOGRAFA_ESCANEADA = 'AUTOGRAFA_ESCANEADA', 'Autógrafa escaneada'
        DIGITAL = 'DIGITAL', 'Digital / e.firma'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='contratos'
    )

    plantilla = models.ForeignKey(
        PlantillaDocumento,
        on_delete=models.PROTECT,
        related_name='contratos_generados',
        blank=True,
        null=True,
    )

    tipo_contrato = models.CharField(
        max_length=30,
        choices=TipoContrato.choices,
        blank=True,
        null=True,
    )
    numero_prueba = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        verbose_name='Número de contrato de prueba',
        help_text='Aplica solo para contratos de prueba: 1, 2 o 3.'
    )
    tipo_relacion = models.CharField(
        max_length=30,
        choices=TipoRelacion.choices,
        blank=True,
        null=True,
        verbose_name='Tipo de relación laboral',
    )
    tipo_regimen_inicial = models.CharField(
        max_length=30,
        choices=TipoRegimenInicial.choices,
        blank=True,
        null=True,
        verbose_name='Régimen inicial',
    )
    dias_regimen_inicial = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        validators=[MinValueValidator(1)],
        verbose_name='Duración del régimen inicial (días)',
    )
    motivo_temporalidad = models.TextField(blank=True, null=True)
    supuesto_temporalidad = models.TextField(blank=True, null=True)

    fecha_inicio = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha de inicio del contrato'
    )

    fecha_fin = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha de término del contrato'
    )

    configuracion_salarial = models.ForeignKey(
        'direccion.ConfiguracionSalarioContractual',
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name='contratos',
        verbose_name='Configuración salarial aplicada',
    )
    salario_minimo_referencia = models.ForeignKey(
        'direccion.SalarioMinimoGeneral',
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name='contratos_validados',
        verbose_name='Salario mínimo general de referencia',
        help_text=(
            'Salario mínimo general vigente utilizado para validar el contrato.'
        ),
    )
    salario_contractual_diario = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        verbose_name='Salario diario aplicado al contrato',
        help_text='Copia histórica del monto utilizado al generar el contrato.',
    )

    archivo_generado = models.FileField(
        upload_to='recursos_humanos/contratos/generados/',
        blank=True,
        null=True
    )

    tipo_firma = models.CharField(
        max_length=30,
        choices=TipoFirma.choices,
        default=TipoFirma.AUTOGRAFA_ESCANEADA
    )

    archivo_firmado = models.FileField(
        upload_to='recursos_humanos/contratos/firmados/',
        blank=True,
        null=True
    )

    # Campos preparados para firma digital / e.firma futura
    folio_firma_digital = models.CharField(max_length=120, blank=True, null=True)
    certificado_firma_digital = models.TextField(blank=True, null=True)
    evidencia_firma_digital = models.FileField(
        upload_to='recursos_humanos/contratos/evidencias_firma_digital/',
        blank=True,
        null=True
    )

    observaciones_firma = models.TextField(blank=True, null=True)

    estado = models.CharField(
        max_length=30,
        choices=EstadoContrato.choices,
        default=EstadoContrato.GENERADO
    )

    fecha_generacion = models.DateTimeField(auto_now_add=True)
    fecha_generacion_documento = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Fecha real de generación del documento',
    )
    fecha_firma = models.DateField(blank=True, null=True)

    observaciones = models.TextField(blank=True, null=True)

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='contratos_trabajador_creados',
        verbose_name='Creado por',
    )
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='contratos_trabajador_actualizados',
        verbose_name='Actualizado por',
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    @property
    def tipo_contrato_flujo_display(self):
        if self.tipo_relacion:
            if (
                self.tipo_regimen_inicial == self.TipoRegimenInicial.PRUEBA
                and self.numero_prueba in (1, 2, 3)
            ):
                return f'Contrato de prueba {self.numero_prueba}'
            if (
                self.tipo_relacion == self.TipoRelacion.TIEMPO_DETERMINADO
                and self.tipo_regimen_inicial == self.TipoRegimenInicial.NINGUNO
                and self.numero_prueba is None
                and self.fecha_inicio
                and self.fecha_fin
                and self.fecha_fin
                == self.fecha_inicio + relativedelta(years=1) - timedelta(days=1)
            ):
                return 'Contrato anual'
            etiqueta = self.get_tipo_relacion_display()
            if self.tipo_regimen_inicial == self.TipoRegimenInicial.PRUEBA:
                regimen = 'Periodo de prueba'
                if self.dias_regimen_inicial:
                    regimen = f'{regimen}: {self.dias_regimen_inicial} días'
                return f'{etiqueta} · {regimen}'
            if self.tipo_regimen_inicial == self.TipoRegimenInicial.CAPACITACION_INICIAL:
                regimen = 'Capacitación inicial'
                if self.dias_regimen_inicial:
                    regimen = f'{regimen}: {self.dias_regimen_inicial} días'
                return f'{etiqueta} · {regimen}'
            return etiqueta

        if self.tipo_contrato == self.TipoContrato.PRUEBA_30_DIAS:
            if self.numero_prueba:
                return f'Prueba 30 días {self.numero_prueba}/3'
            return 'Prueba 30 días'

        if self.tipo_contrato == self.TipoContrato.CONTRATO_1_ANIO:
            return 'Contrato anual'

        return 'Sin clasificación contractual'


    @property
    def vigencia_texto(self):
        if self.fecha_inicio and self.fecha_fin:
            return f'{self.fecha_inicio.strftime("%d/%m/%Y")} al {self.fecha_fin.strftime("%d/%m/%Y")}'

        if self.fecha_inicio:
            return f'Desde {self.fecha_inicio.strftime("%d/%m/%Y")}'

        return 'Sin vigencia'

    class Meta:
        verbose_name = 'Contrato de trabajador'
        verbose_name_plural = 'Contratos de trabajadores'
        ordering = ['-fecha_generacion']

    def __str__(self):
        return f'{self.tipo_contrato_flujo_display} - {self.trabajador.nombre_completo}'

class ActaAdministrativa(models.Model):

    class TipoActa(models.TextChoices):
        FALTA_LABORAL = 'FALTA_LABORAL', 'Falta laboral'
        RETARDO = 'RETARDO', 'Retardo'
        ABANDONO_PUESTO = 'ABANDONO_PUESTO', 'Abandono de puesto'
        INCUMPLIMIENTO_ACTIVIDADES = 'INCUMPLIMIENTO_ACTIVIDADES', 'Incumplimiento de actividades'
        CONDUCTA_INAPROPIADA = 'CONDUCTA_INAPROPIADA', 'Conducta inapropiada'
        DANO_EQUIPO = 'DANO_EQUIPO', 'Daño o mal uso de equipo'
        OTRO = 'OTRO', 'Otro'

    class EstadoActa(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        GENERADA = 'GENERADA', 'Generada'
        FIRMADA = 'FIRMADA', 'Firmada'
        CANCELADA = 'CANCELADA', 'Cancelada'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='actas_administrativas'
    )

    plantilla = models.ForeignKey(
        PlantillaDocumento,
        on_delete=models.PROTECT,
        related_name='actas_administrativas_generadas',
        blank=True,
        null=True
    )

    tipo_acta = models.CharField(
        max_length=40,
        choices=TipoActa.choices,
        default=TipoActa.FALTA_LABORAL,
        verbose_name='Tipo de acta'
    )

    fecha_acta = models.DateField(
        default=timezone.now,
        verbose_name='Fecha del acta'
    )

    hora_acta = models.TimeField(
        default=time(10, 0),
        verbose_name='Hora del acta'
    )

    fecha_hechos = models.DateField(
        verbose_name='Fecha de los hechos'
    )

    descripcion_hechos = models.TextField(
        verbose_name='Descripción de los hechos'
    )

    testigo_1 = models.CharField(
        max_length=180,
        verbose_name='Testigo 1',
        blank=True,
        null=True
    )

    testigo_2 = models.CharField(
        max_length=180,
        verbose_name='Testigo 2',
        blank=True,
        null=True
    )

    representante_nombre = models.CharField(
        max_length=180,
        default='JAIME ANTONIO SÁNCHEZ ANDRADE',
        verbose_name='Representante'
    )

    representante_cargo = models.CharField(
        max_length=120,
        default='DIRECTOR DE LA EMPRESA',
        verbose_name='Cargo del representante'
    )

    empresa_nombre = models.CharField(
        max_length=220,
        blank=True,
        null=True,
        verbose_name='Empresa'
    )

    empresa_domicilio = models.TextField(
        blank=True,
        null=True,
        verbose_name='Domicilio de la empresa'
    )

    lugar_cierre = models.CharField(
        max_length=120,
        default='XALAPA, VER.',
        verbose_name='Lugar de cierre'
    )

    documento_generado = models.FileField(
        upload_to='recursos_humanos/actas/generadas/',
        blank=True,
        null=True
    )

    documento_firmado = models.FileField(
        upload_to='recursos_humanos/actas/firmadas/',
        blank=True,
        null=True
    )

    fecha_firma = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha de firma'
    )

    observaciones_internas = models.TextField(
        blank=True,
        null=True,
        verbose_name='Observaciones internas'
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoActa.choices,
        default=EstadoActa.BORRADOR
    )

    activo = models.BooleanField(default=True)

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='actas_administrativas_registradas'
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Acta administrativa'
        verbose_name_plural = 'Actas administrativas'
        ordering = ['-fecha_acta', '-id']
        indexes = [
            models.Index(fields=['fecha_acta']),
            models.Index(fields=['fecha_hechos']),
            models.Index(fields=['tipo_acta']),
            models.Index(fields=['estado']),
            models.Index(fields=['activo']),
        ]

    def __str__(self):
        return f'{self.get_tipo_acta_display()} - {self.trabajador.nombre_completo}'

    @property
    def fecha_acta_texto(self):
        return self.fecha_acta.strftime('%d/%m/%Y') if self.fecha_acta else ''

    @property
    def fecha_hechos_texto(self):
        return self.fecha_hechos.strftime('%d/%m/%Y') if self.fecha_hechos else ''

    @property
    def hora_acta_texto(self):
        if self.hora_acta:
            return self.hora_acta.strftime('%I:%M %p')
        return ''

    def clean(self):
        errores = {}

        if self.fecha_hechos and self.fecha_acta:
            if self.fecha_hechos > self.fecha_acta:
                errores['fecha_hechos'] = 'La fecha de los hechos no puede ser posterior a la fecha del acta.'

        if not self.descripcion_hechos:
            errores['descripcion_hechos'] = 'Debes capturar la descripción de los hechos.'

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        if self.trabajador_id and self.trabajador:
            empresa = self.trabajador.empresa

            if empresa:
                self.empresa_nombre = (
                    getattr(empresa, 'razon_social', None)
                    or getattr(empresa, 'nombre_comercial', None)
                    or str(empresa)
                )

                self.empresa_domicilio = (
                    getattr(empresa, 'domicilio_fiscal', None)
                    or ''
                )

                self.lugar_cierre = (
                    getattr(empresa, 'lugar_firma', None)
                    or self.lugar_cierre
                    or 'XALAPA, VER.'
                )

        self.full_clean()
        super().save(*args, **kwargs)

class Memorandum(models.Model):

    class DestinatarioTipo(models.TextChoices):
        TODO_PERSONAL = 'TODO_PERSONAL', 'Todo el personal'
        EMPRESA = 'EMPRESA', 'Empresa'
        AREA = 'AREA', 'Área'
        TRABAJADOR = 'TRABAJADOR', 'Trabajador específico'
        TRABAJADORES = 'TRABAJADORES', 'Trabajadores seleccionados'

    class EstadoMemorandum(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        GENERADO = 'GENERADO', 'Generado'
        FIRMADO = 'FIRMADO', 'Firmado'
        CANCELADO = 'CANCELADO', 'Cancelado'

    empresa = models.ForeignKey(
        'direccion.Empresa',
        on_delete=models.PROTECT,
        related_name='memorandums',
        blank=True,
        null=True,
        verbose_name='Empresa'
    )

    area = models.ForeignKey(
        Area,
        on_delete=models.PROTECT,
        related_name='memorandums',
        blank=True,
        null=True,
        verbose_name='Área'
    )

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='memorandums',
        blank=True,
        null=True,
        verbose_name='Trabajador'
    )

    destinatarios = models.ManyToManyField(
        Trabajador,
        related_name='memorandums_colectivos',
        blank=True,
        verbose_name='Trabajadores destinatarios',
    )

    tipo_destinatario = models.CharField(
        max_length=30,
        choices=DestinatarioTipo.choices,
        default=DestinatarioTipo.TODO_PERSONAL,
        verbose_name='Dirigido a'
    )

    folio = models.CharField(
        max_length=30,
        unique=True,
        blank=True,
        null=True,
        editable=False,
        verbose_name='Folio',
    )

    dia_no_laborable = models.OneToOneField(
        'DiaNoLaborable',
        on_delete=models.PROTECT,
        related_name='memorandum',
        blank=True,
        null=True,
        verbose_name='Día no laborable relacionado',
    )

    fecha_emision = models.DateField(
        default=timezone.now,
        verbose_name='Fecha de emisión'
    )

    asunto = models.CharField(
        max_length=220,
        verbose_name='Asunto'
    )

    contenido = models.TextField(
        verbose_name='Contenido del memorándum'
    )

    fecha_relacionada = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha relacionada'
    )

    fecha_fin_periodo = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha fin del periodo'
    )

    fecha_reincorporacion = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha de reincorporación'
    )

    representante_nombre = models.CharField(
        max_length=180,
        default='JAIME ANTONIO SÁNCHEZ ANDRADE',
        verbose_name='Representante'
    )

    representante_cargo = models.CharField(
        max_length=120,
        default='DIRECCIÓN GENERAL',
        verbose_name='Cargo del representante'
    )

    empresa_nombre = models.CharField(
        max_length=220,
        blank=True,
        null=True,
        verbose_name='Nombre de empresa'
    )

    empresa_domicilio = models.TextField(
        blank=True,
        null=True,
        verbose_name='Domicilio de empresa'
    )

    empresa_correo = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name='Correo de empresa'
    )

    empresa_telefono = models.CharField(
        max_length=80,
        blank=True,
        null=True,
        verbose_name='Teléfono de empresa'
    )

    empresa_web = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name='Sitio web'
    )

    lugar_firma = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name='Lugar de firma'
    )

    plantilla = models.ForeignKey(
        PlantillaDocumento,
        on_delete=models.PROTECT,
        related_name='memorandums_generados',
        blank=True,
        null=True
    )

    documento_generado = models.FileField(
        upload_to='recursos_humanos/memorandums/generados/',
        blank=True,
        null=True
    )

    documento_firmado = models.FileField(
        upload_to='recursos_humanos/memorandums/firmados/',
        blank=True,
        null=True
    )

    fecha_firma = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha de firma'
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoMemorandum.choices,
        default=EstadoMemorandum.BORRADOR
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
        verbose_name='Observaciones internas'
    )

    activo = models.BooleanField(default=True)

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='memorandums_registrados'
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Memorándum'
        verbose_name_plural = 'Memorándums'
        ordering = ['-fecha_emision', '-id']

    def __str__(self):
        return f'{self.asunto} - {self.fecha_emision}'

    @property
    def destinatario_texto(self):
        if self.tipo_destinatario == self.DestinatarioTipo.TODO_PERSONAL:
            return 'A TODO EL PERSONAL DE LA EMPRESA'

        if self.tipo_destinatario == self.DestinatarioTipo.EMPRESA and self.empresa:
            return f'A TODO EL PERSONAL DE {self.empresa_nombre or self.empresa}'

        if self.tipo_destinatario == self.DestinatarioTipo.AREA and self.area:
            return f'AL ÁREA DE {self.area.nombre.upper()}'

        if self.tipo_destinatario == self.DestinatarioTipo.TRABAJADOR and self.trabajador:
            return self.trabajador.nombre_completo.upper()

        if self.tipo_destinatario == self.DestinatarioTipo.TRABAJADORES:
            nombres = [
                trabajador.nombre_completo.upper()
                for trabajador in self.destinatarios.all()
            ]
            if nombres:
                return 'A: ' + ', '.join(nombres)

        return 'A TODO EL PERSONAL DE LA EMPRESA'

    def save(self, *args, **kwargs):
        empresa_base = self.empresa

        if not empresa_base and self.trabajador_id and self.trabajador and self.trabajador.empresa:
            empresa_base = self.trabajador.empresa

        if empresa_base and not self.empresa_id:
            self.empresa = empresa_base

        if empresa_base:
            self.empresa_nombre = (
                getattr(empresa_base, 'razon_social', None)
                or getattr(empresa_base, 'nombre_comercial', None)
                or str(empresa_base)
            )

            self.empresa_domicilio = (
                getattr(empresa_base, 'domicilio_fiscal', None)
                or ''
            )

            self.lugar_firma = (
                getattr(empresa_base, 'lugar_firma', None)
                or self.lugar_firma
                or 'Xalapa, Ver.'
            )

            self.empresa_correo = getattr(empresa_base, 'correo', None) or self.empresa_correo or ''
            self.empresa_telefono = getattr(empresa_base, 'telefono', None) or self.empresa_telefono or ''
            self.empresa_web = getattr(empresa_base, 'sitio_web', None) or self.empresa_web or ''
            self.representante_nombre = (
                getattr(empresa_base, 'representante_legal', None)
                or self.representante_nombre
            )

        self.full_clean()
        super().save(*args, **kwargs)

        if not self.folio:
            anio = self.fecha_emision.year if self.fecha_emision else timezone.localdate().year
            self.folio = f'MEM-{anio}-{self.pk:04d}'
            type(self).objects.filter(pk=self.pk).update(folio=self.folio)

        if self.dia_no_laborable_id:
            DiaNoLaborable.objects.filter(pk=self.dia_no_laborable_id).update(
                referencia=self.folio
            )

class CartaRecomendacion(models.Model):

    class TipoPersona(models.TextChoices):
        TRABAJADOR = 'TRABAJADOR', 'Trabajador registrado'
        EXTERNO = 'EXTERNO', 'Persona externa'

    class EstadoCarta(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        GENERADA = 'GENERADA', 'Generada'
        FIRMADA = 'FIRMADA', 'Firmada'
        CANCELADA = 'CANCELADA', 'Cancelada'

    empresa = models.ForeignKey(
        'direccion.Empresa',
        on_delete=models.PROTECT,
        related_name='cartas_recomendacion',
        blank=True,
        null=True,
        verbose_name='Empresa'
    )

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='cartas_recomendacion',
        blank=True,
        null=True,
        verbose_name='Trabajador'
    )

    tipo_persona = models.CharField(
        max_length=30,
        choices=TipoPersona.choices,
        default=TipoPersona.TRABAJADOR,
        verbose_name='Tipo de persona'
    )

    persona_recomendada = models.CharField(
        max_length=220,
        verbose_name='Persona recomendada'
    )

    fecha_emision = models.DateField(
        default=timezone.now,
        verbose_name='Fecha de emisión'
    )

    destinatario = models.CharField(
        max_length=180,
        default='A QUIEN CORRESPONDA',
        verbose_name='Destinatario'
    )

    asunto = models.CharField(
        max_length=180,
        default='Carta de recomendación',
        verbose_name='Asunto'
    )

    anios_conocer = models.PositiveSmallIntegerField(
        default=1,
        verbose_name='Años de conocer a la persona'
    )

    descripcion_recomendacion = models.TextField(
        verbose_name='Descripción de la recomendación'
    )

    representante_nombre = models.CharField(
        max_length=180,
        default='JAIME ANTONIO SÁNCHEZ ANDRADE',
        verbose_name='Representante'
    )

    representante_cargo = models.CharField(
        max_length=120,
        default='DIRECTOR GENERAL',
        verbose_name='Cargo del representante'
    )

    empresa_nombre = models.CharField(
        max_length=220,
        blank=True,
        null=True,
        verbose_name='Nombre de empresa'
    )

    empresa_domicilio = models.TextField(
        blank=True,
        null=True,
        verbose_name='Domicilio de empresa'
    )

    empresa_correo = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name='Correo de empresa'
    )

    empresa_telefono = models.CharField(
        max_length=80,
        blank=True,
        null=True,
        verbose_name='Teléfono de empresa'
    )

    empresa_web = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name='Sitio web'
    )

    lugar_firma = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name='Lugar de firma'
    )

    plantilla = models.ForeignKey(
        PlantillaDocumento,
        on_delete=models.PROTECT,
        related_name='cartas_recomendacion_generadas',
        blank=True,
        null=True
    )

    documento_generado = models.FileField(
        upload_to='recursos_humanos/cartas_recomendacion/generadas/',
        blank=True,
        null=True
    )

    documento_firmado = models.FileField(
        upload_to='recursos_humanos/cartas_recomendacion/firmadas/',
        blank=True,
        null=True
    )

    fecha_firma = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha de firma'
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoCarta.choices,
        default=EstadoCarta.BORRADOR
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
        verbose_name='Observaciones internas'
    )

    activo = models.BooleanField(default=True)

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='cartas_recomendacion_registradas'
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Carta de recomendación'
        verbose_name_plural = 'Cartas de recomendación'
        ordering = ['-fecha_emision', '-id']

    def __str__(self):
        return f'{self.persona_recomendada} - {self.fecha_emision}'

    def save(self, *args, **kwargs):
        if self.trabajador_id and self.trabajador:
            if not self.persona_recomendada:
                self.persona_recomendada = self.trabajador.nombre_completo

            if not self.empresa and self.trabajador.empresa:
                self.empresa = self.trabajador.empresa

        empresa_base = self.empresa

        if empresa_base:
            self.empresa_nombre = (
                getattr(empresa_base, 'razon_social', None)
                or getattr(empresa_base, 'nombre_comercial', None)
                or str(empresa_base)
            )

            self.empresa_domicilio = (
                getattr(empresa_base, 'domicilio_fiscal', None)
                or ''
            )

            self.lugar_firma = (
                getattr(empresa_base, 'lugar_firma', None)
                or self.lugar_firma
                or 'Xalapa, Ver.'
            )

            self.empresa_correo = getattr(empresa_base, 'correo', None) or self.empresa_correo or ''
            self.empresa_telefono = getattr(empresa_base, 'telefono', None) or self.empresa_telefono or ''
            self.empresa_web = getattr(empresa_base, 'sitio_web', None) or self.empresa_web or ''

        self.full_clean()
        super().save(*args, **kwargs)

class IntencionRenuncia(models.Model):

    class EstadoIntencion(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente'
        CONTACTADO = 'CONTACTADO', 'Contactado'
        AUTORIZADO_RECEPCION_RH = (
            'AUTORIZADO_RECEPCION_RH',
            'Autorizado para recepción por RH',
        )
        DESCARTADO = 'DESCARTADO', 'Descartado'
        CONVERTIDO_RENUNCIA = 'CONVERTIDO_RENUNCIA', 'Convertido en renuncia'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='intenciones_renuncia',
        verbose_name='Trabajador'
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='intenciones_renuncia',
        verbose_name='Usuario'
    )

    fecha_ingreso = models.DateTimeField(
        default=timezone.now,
        verbose_name='Fecha y hora de ingreso'
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoIntencion.choices,
        default=EstadoIntencion.PENDIENTE,
        verbose_name='Estado'
    )

    observaciones_rh = models.TextField(
        blank=True,
        null=True,
        verbose_name='Observaciones de RH'
    )

    atendido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='intenciones_renuncia_atendidas',
        verbose_name='Atendido por'
    )

    fecha_atencion = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Fecha de atención'
    )

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Intención de renuncia'
        verbose_name_plural = 'Intenciones de renuncia'
        ordering = ['-fecha_ingreso', '-id']

    def __str__(self):
        return f'{self.trabajador} - {self.get_estado_display()}'

    @property
    def esta_pendiente(self):
        return self.estado == self.EstadoIntencion.PENDIENTE

    def clean(self):
        super().clean()
        if self.trabajador_id and self.estado in {
            self.EstadoIntencion.PENDIENTE,
            self.EstadoIntencion.CONTACTADO,
            self.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
        }:
            duplicada = IntencionRenuncia.objects.filter(
                trabajador_id=self.trabajador_id,
                activo=True,
                estado__in=[
                    self.EstadoIntencion.PENDIENTE,
                    self.EstadoIntencion.CONTACTADO,
                    self.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
                ],
            )
            if self.pk:
                duplicada = duplicada.exclude(pk=self.pk)
            if duplicada.exists():
                raise ValidationError(
                    {'trabajador': 'El trabajador ya tiene una intención de renuncia abierta.'}
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

class RenunciaVoluntaria(models.Model):

    class EstadoRenuncia(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        GENERADA = 'GENERADA', 'Generada'
        FIRMADA = 'FIRMADA', 'Firmada'
        RECIBIDA_RH = 'RECIBIDA_RH', 'Recibida por RH'
        CANCELADA = 'CANCELADA', 'Cancelada'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='renuncias_voluntarias',
        verbose_name='Trabajador'
    )

    intencion_renuncia = models.ForeignKey(
        IntencionRenuncia,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='renuncias_voluntarias',
        verbose_name='Intención de renuncia'
    )

    plantilla = models.ForeignKey(
        PlantillaDocumento,
        on_delete=models.PROTECT,
        related_name='renuncias_voluntarias_generadas',
        blank=True,
        null=True,
        verbose_name='Plantilla'
    )

    fecha_renuncia = models.DateField(
        default=timezone.now,
        verbose_name='Fecha de renuncia'
    )

    fecha_baja = models.DateField(
        verbose_name='Fecha efectiva de baja'
    )

    motivo = models.TextField(
        default='motivos personales y así convenir a mis intereses',
        verbose_name='Motivo de la renuncia'
    )

    testigo_1 = models.CharField(
        max_length=220,
        blank=True,
        null=True,
        verbose_name='Testigo 1'
    )

    testigo_2 = models.CharField(
        max_length=220,
        blank=True,
        null=True,
        verbose_name='Testigo 2'
    )

    empresa_nombre = models.CharField(
        max_length=220,
        blank=True,
        null=True,
        verbose_name='Nombre de empresa'
    )

    empresa_domicilio = models.TextField(
        blank=True,
        null=True,
        verbose_name='Domicilio de empresa'
    )

    empresa_rfc = models.CharField(
        max_length=30,
        blank=True,
        null=True,
        verbose_name='RFC de empresa'
    )

    lugar_firma = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name='Lugar de firma'
    )

    representante_nombre = models.CharField(
        max_length=180,
        default='JAIME ANTONIO SÁNCHEZ ANDRADE',
        verbose_name='Representante'
    )

    representante_cargo = models.CharField(
        max_length=120,
        default='DIRECTOR GENERAL',
        verbose_name='Cargo del representante'
    )

    trabajador_nombre = models.CharField(
        max_length=220,
        blank=True,
        null=True,
        verbose_name='Nombre del trabajador'
    )

    trabajador_curp = models.CharField(
        max_length=30,
        blank=True,
        null=True,
        verbose_name='CURP del trabajador'
    )

    trabajador_puesto = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name='Puesto del trabajador'
    )

    trabajador_area = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name='Área del trabajador'
    )

    documento_generado = models.FileField(
        upload_to='recursos_humanos/renuncias_voluntarias/generadas/',
        blank=True,
        null=True,
        verbose_name='Documento generado'
    )

    documento_firmado = models.FileField(
        upload_to='recursos_humanos/renuncias_voluntarias/firmadas/',
        blank=True,
        null=True,
        verbose_name='Documento firmado'
    )

    fecha_firma = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha de firma'
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoRenuncia.choices,
        default=EstadoRenuncia.BORRADOR,
        verbose_name='Estado'
    )

    observaciones_rh = models.TextField(
        blank=True,
        null=True,
        verbose_name='Observaciones de RH'
    )

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='renuncias_voluntarias_registradas',
        verbose_name='Registrado por'
    )

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Renuncia voluntaria'
        verbose_name_plural = 'Renuncias voluntarias'
        ordering = ['-fecha_renuncia', '-id']

    def __str__(self):
        return f'{self.trabajador_nombre or self.trabajador} - {self.fecha_renuncia}'

    def clean(self):
        super().clean()

        if self.fecha_baja and self.fecha_renuncia:
            if self.fecha_baja < self.fecha_renuncia:
                raise ValidationError({
                    'fecha_baja': 'La fecha efectiva de baja no puede ser menor que la fecha de renuncia.'
                })

    def save(self, *args, **kwargs):
        if self.trabajador_id and self.trabajador:
            self.trabajador_nombre = self.trabajador.nombre_completo

            self.trabajador_curp = (
                getattr(self.trabajador, 'curp', None)
                or ''
            )

            if self.trabajador.puesto:
                self.trabajador_puesto = self.trabajador.puesto.nombre

            if self.trabajador.area:
                self.trabajador_area = self.trabajador.area.nombre

            empresa = self.trabajador.empresa

            if empresa:
                self.empresa_nombre = (
                    getattr(empresa, 'razon_social', None)
                    or getattr(empresa, 'nombre_comercial', None)
                    or str(empresa)
                )

                self.empresa_domicilio = (
                    getattr(empresa, 'domicilio_fiscal', None)
                    or ''
                )

                self.empresa_rfc = (
                    getattr(empresa, 'rfc', None)
                    or ''
                )

                self.lugar_firma = (
                    getattr(empresa, 'lugar_firma', None)
                    or self.lugar_firma
                    or 'Xalapa, Ver.'
                )

        self.full_clean()
        super().save(*args, **kwargs)

class DocumentoTrabajador(models.Model):

    class TipoDocumento(models.TextChoices):
        INE = 'INE', 'INE'
        CURP = 'CURP', 'CURP'
        RFC = 'RFC', 'RFC'
        NSS = 'NSS', 'Número de Seguridad Social'
        COMPROBANTE_DOMICILIO = 'COMPROBANTE_DOMICILIO', 'Comprobante de domicilio'
        ACTA_NACIMIENTO = 'ACTA_NACIMIENTO', 'Acta de nacimiento'
        CARTILLA_MILITAR = 'CARTILLA_MILITAR', 'Cartilla militar'
        COMPROBANTE_ESTUDIOS = 'COMPROBANTE_ESTUDIOS', 'Comprobante de estudios'
        LICENCIA_CONDUCIR = 'LICENCIA_CONDUCIR', 'Licencia de conducir'
        INFONAVIT = 'INFONAVIT', 'Documento INFONAVIT'
        IMSS = 'IMSS', 'Documento IMSS'
        EXAMEN_MEDICO = 'EXAMEN_MEDICO', 'Examen médico'
        OTRO = 'OTRO', 'Otro'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.CASCADE,
        related_name='documentos'
    )

    tipo_documento = models.CharField(
        max_length=40,
        choices=TipoDocumento.choices
    )

    nombre = models.CharField(max_length=160)
    archivo = models.FileField(upload_to='recursos_humanos/expedientes/documentos/')

    fecha_documento = models.DateField(blank=True, null=True)
    fecha_vencimiento = models.DateField(blank=True, null=True)

    observaciones = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Documento del trabajador'
        verbose_name_plural = 'Documentos de trabajadores'
        ordering = ['trabajador__apellido_paterno', 'tipo_documento', '-creado_en']

    def __str__(self):
        return f'{self.nombre} - {self.trabajador.nombre_completo}'


class CreditoInfonavit(models.Model):
    class Estado(models.TextChoices):
        DECLARADO = 'DECLARADO', 'Declarado por el trabajador'
        VERIFICADO = 'VERIFICADO', 'Verificado en portal'
        ACTIVO = 'ACTIVO', 'Con retención activa'
        SUSPENDIDO = 'SUSPENDIDO', 'Suspendido'
        FINALIZADO = 'FINALIZADO', 'Finalizado'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='creditos_infonavit',
    )
    numero_credito = models.CharField(
        max_length=80,
        blank=True,
        null=True,
        unique=True,
        verbose_name='Número de crédito',
    )
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.DECLARADO,
    )
    fecha_declaracion = models.DateField(default=timezone.localdate)
    verificado_portal = models.BooleanField(default=False)
    fecha_verificacion = models.DateField(blank=True, null=True)
    verificado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='creditos_infonavit_verificados',
        blank=True,
        null=True,
    )
    observaciones = models.TextField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Crédito Infonavit'
        verbose_name_plural = 'Créditos Infonavit'
        ordering = ['-actualizado_en']
        indexes = [
            models.Index(fields=['trabajador', 'estado']),
            models.Index(fields=['verificado_portal']),
        ]

    def __str__(self):
        numero = self.numero_credito or 'pendiente de capturar'
        return f'{self.trabajador.nombre_completo} - {numero}'

    def clean(self):
        errores = {}
        self.numero_credito = (self.numero_credito or '').strip() or None

        if self.verificado_portal:
            if not self.numero_credito:
                errores['numero_credito'] = 'Capture el número antes de verificar el crédito.'
            if not self.fecha_verificacion:
                errores['fecha_verificacion'] = 'Indique cuándo se verificó en el portal.'
            if not self.verificado_por:
                errores['verificado_por'] = 'Indique quién realizó la verificación.'
        elif self.fecha_verificacion or self.verificado_por:
            errores['verificado_portal'] = (
                'Marque el crédito como verificado para registrar fecha y responsable.'
            )

        estados_abiertos = [self.Estado.DECLARADO, self.Estado.VERIFICADO, self.Estado.ACTIVO]
        if self.estado in estados_abiertos and self.trabajador_id:
            duplicado = CreditoInfonavit.objects.filter(
                trabajador_id=self.trabajador_id,
                estado__in=estados_abiertos,
            )
            if self.pk:
                duplicado = duplicado.exclude(pk=self.pk)
            if duplicado.exists():
                errores['trabajador'] = 'El trabajador ya tiene un expediente Infonavit abierto.'

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class AvisoInfonavit(models.Model):
    class Tipo(models.TextChoices):
        RETENCION = 'RETENCION', 'Aviso de retención'
        SUSPENSION = 'SUSPENSION', 'Aviso de suspensión'
        MODIFICACION = 'MODIFICACION', 'Aviso de modificación'

    class Periodicidad(models.TextChoices):
        QUINCENAL = 'QUINCENAL', 'Quincenal'
        MENSUAL = 'MENSUAL', 'Mensual'
        BIMESTRAL = 'BIMESTRAL', 'Bimestral'
        OTRA = 'OTRA', 'Otra'

    class Estado(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente de aplicar'
        VIGENTE = 'VIGENTE', 'Vigente'
        SUSTITUIDO = 'SUSTITUIDO', 'Sustituido por otro aviso'
        CANCELADO = 'CANCELADO', 'Cancelado'

    credito = models.ForeignKey(
        CreditoInfonavit,
        on_delete=models.PROTECT,
        related_name='avisos',
    )
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    fecha_aviso = models.DateField()
    fecha_inicio_aplicacion = models.DateField()
    archivo = models.FileField(upload_to='recursos_humanos/infonavit/avisos/')
    cuota_aviso = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
        help_text='Cuota total indicada en el documento fuente.',
    )
    periodicidad = models.CharField(
        max_length=20,
        choices=Periodicidad.choices,
        blank=True,
        null=True,
    )
    numero_descuentos = models.PositiveSmallIntegerField(blank=True, null=True)
    descuento_quincenal = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
        help_text='Importe informativo confirmado por RRHH para cada quincena.',
    )
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    observaciones = models.TextField(blank=True, null=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='avisos_infonavit_registrados',
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Aviso Infonavit'
        verbose_name_plural = 'Avisos Infonavit'
        ordering = ['-fecha_aviso', '-creado_en']
        indexes = [
            models.Index(fields=['credito', 'estado']),
            models.Index(fields=['tipo', 'fecha_inicio_aplicacion']),
        ]

    def __str__(self):
        return f'{self.get_tipo_display()} - {self.credito.trabajador.nombre_completo}'

    def clean(self):
        errores = {}
        campos_descuento = {
            'cuota_aviso': self.cuota_aviso,
            'periodicidad': self.periodicidad,
            'numero_descuentos': self.numero_descuentos,
            'descuento_quincenal': self.descuento_quincenal,
        }

        if self.tipo in [self.Tipo.RETENCION, self.Tipo.MODIFICACION]:
            for campo, valor in campos_descuento.items():
                if valor in [None, '']:
                    errores[campo] = 'Este dato es obligatorio para una retención o modificación.'
        elif self.tipo == self.Tipo.SUSPENSION and any(
            valor not in [None, ''] for valor in campos_descuento.values()
        ):
            errores['tipo'] = 'Un aviso de suspensión no debe registrar importes de descuento.'

        for campo in ['cuota_aviso', 'descuento_quincenal']:
            valor = getattr(self, campo)
            if valor is not None and valor <= 0:
                errores[campo] = 'El importe debe ser mayor que cero.'

        if self.numero_descuentos is not None and self.numero_descuentos <= 0:
            errores['numero_descuentos'] = 'Debe indicar al menos un descuento.'

        if self.fecha_aviso and self.fecha_inicio_aplicacion:
            if self.fecha_inicio_aplicacion < self.fecha_aviso:
                errores['fecha_inicio_aplicacion'] = (
                    'La aplicación no puede comenzar antes de la fecha del aviso.'
                )

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

class DescuentoProgramadoInfonavit(models.Model):

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        CONFIRMADO = "CONFIRMADO", "Confirmado en nómina"
        OMITIDO = "OMITIDO", "Omitido"
        CANCELADO = "CANCELADO", "Cancelado"

    aviso = models.ForeignKey(
        AvisoInfonavit,
        on_delete=models.PROTECT,
        related_name="descuentos_programados",
    )

    numero_parcialidad = models.PositiveSmallIntegerField(
        verbose_name="Número de parcialidad",
    )

    fecha_programada = models.DateField(
        verbose_name="Fecha programada",
    )

    importe = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="Importe esperado",
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )

    gestionado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="descuentos_infonavit_gestionados",
        blank=True,
        null=True,
    )

    gestionado_en = models.DateTimeField(
        blank=True,
        null=True,
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
    )

    creado_en = models.DateTimeField(
        auto_now_add=True,
    )

    actualizado_en = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        verbose_name = "Descuento programado Infonavit"
        verbose_name_plural = "Descuentos programados Infonavit"
        ordering = [
            "fecha_programada",
            "numero_parcialidad",
        ]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "aviso",
                    "numero_parcialidad",
                ],
                name="rrhh_infonavit_aviso_parcialidad_unica",
            ),
            models.CheckConstraint(
                condition=models.Q(importe__gt=0),
                name="rrhh_infonavit_importe_positivo",
            ),
        ]
        indexes = [
            models.Index(
                fields=[
                    "estado",
                    "fecha_programada",
                ],
                name="rrhh_inf_desc_estado_fecha",
            ),
            models.Index(
                fields=[
                    "aviso",
                    "estado",
                ],
                name="rrhh_inf_desc_aviso_estado",
            ),
        ]

    def __str__(self):
        return (
            f"{self.aviso.credito.trabajador.nombre_completo} - "
            f"Parcialidad {self.numero_parcialidad} - "
            f"{self.fecha_programada:%d/%m/%Y}"
        )

    def clean(self):
        errores = {}
        gestionado = self.estado != self.Estado.PENDIENTE

        if gestionado and not self.gestionado_por_id:
            errores['gestionado_por'] = 'Un descuento resuelto debe indicar quién lo gestionó.'
        if gestionado and not self.gestionado_en:
            errores['gestionado_en'] = 'Un descuento resuelto debe indicar cuándo se gestionó.'
        if not gestionado and (self.gestionado_por_id or self.gestionado_en):
            errores['estado'] = 'Un descuento pendiente no puede tener datos de gestión.'
        if self.estado == self.Estado.OMITIDO and not (self.observaciones or '').strip():
            errores['observaciones'] = 'Debe indicar el motivo de la omisión.'

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

class ResguardoTrabajador(models.Model):

    class EstadoResguardo(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        GENERADO = 'GENERADO', 'Generado'
        ACTIVO = 'ACTIVO', 'Activo'
        DEVUELTO = 'DEVUELTO', 'Devuelto'
        DANADO = 'DANADO', 'Dañado'
        EXTRAVIADO = 'EXTRAVIADO', 'Extraviado'
        CANCELADO = 'CANCELADO', 'Cancelado'
        CERRADO = "CERRADO", "Cerrado"

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='resguardos',
        blank=True,
        null=True,
    )

    persona_operativa = models.ForeignKey(
        PersonaOperativa,
        on_delete=models.PROTECT,
        related_name='resguardos_individuales',
        blank=True,
        null=True,
    )

    plantilla = models.ForeignKey(
        PlantillaDocumento,
        on_delete=models.PROTECT,
        related_name='resguardos_generados',
        blank=True,
        null=True
    )

    responsable_entrega = models.CharField(
        max_length=180,
        blank=True,
        null=True
    )

    fecha_entrega = models.DateField()

    estado = models.CharField(
        max_length=30,
        choices=EstadoResguardo.choices,
        default=EstadoResguardo.BORRADOR
    )

    documento_generado = models.FileField(
        upload_to='recursos_humanos/resguardos/generados/',
        blank=True,
        null=True
    )

    documento_firmado = models.FileField(
        upload_to='recursos_humanos/resguardos/firmados/',
        blank=True,
        null=True
    )

    fecha_firma = models.DateField(blank=True, null=True)

    evidencia_fotografica_1 = models.ImageField(
        upload_to='recursos_humanos/resguardos/evidencias/',
        blank=True,
        null=True
    )

    evidencia_fotografica_2 = models.ImageField(
        upload_to='recursos_humanos/resguardos/evidencias/',
        blank=True,
        null=True
    )

    evidencia_fotografica_3 = models.ImageField(
        upload_to='recursos_humanos/resguardos/evidencias/',
        blank=True,
        null=True
    )

    observaciones = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Resguardo de trabajador'
        verbose_name_plural = 'Resguardos de trabajadores'
        ordering = ['-fecha_entrega', '-id']
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(trabajador__isnull=False)
                    | models.Q(persona_operativa__isnull=False)
                ),
                name='rrhh_resguardo_con_persona',
            ),
        ]

    @property
    def persona_resguardada(self):
        if self.persona_operativa_id:
            return self.persona_operativa
        return self.trabajador

    def __str__(self):
        return f'Resguardo #{self.id} - {self.persona_resguardada.nombre_completo}'


class DetalleResguardoTrabajador(models.Model):
    class TipoControl(models.TextChoices):
        POR_CLASIFICAR = (
            "POR_CLASIFICAR",
            "Por clasificar",
        )
        RETORNABLE = (
            "RETORNABLE",
            "Requiere devolución física",
        )
        DESGASTE_USO = (
            "DESGASTE_USO",
            "Se consume o desgasta por uso",
        )

    class TipoArticulo(models.TextChoices):
        CELULAR = 'CELULAR', 'Celular'
        LAPTOP = 'LAPTOP', 'Laptop'
        TABLET = 'TABLET', 'Tablet'
        UNIFORME = 'UNIFORME', 'Uniforme'
        EPP = 'EPP', 'Equipo de protección personal'
        HERRAMIENTA = 'HERRAMIENTA', 'Herramienta'
        EQUIPO_TRABAJO = 'EQUIPO_TRABAJO', 'Equipo de trabajo'
        VEHICULO = 'VEHICULO', 'Vehículo'
        OTRO = 'OTRO', 'Otro'

    tipo_control = models.CharField(
        max_length=30,
        choices=TipoControl.choices,
        default=TipoControl.POR_CLASIFICAR,
        verbose_name="Tipo de control",
    )

    resguardo = models.ForeignKey(
        ResguardoTrabajador,
        on_delete=models.CASCADE,
        related_name='detalles'
    )

    tipo_articulo = models.CharField(
        max_length=40,
    )

    def get_tipo_articulo_display(self):
        return dict(self.TipoArticulo.choices).get(self.tipo_articulo, self.tipo_articulo)

    nombre_articulo = models.CharField(max_length=180)

    cantidad = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=1
    )

    talla = models.CharField(max_length=80, blank=True, null=True)
    color = models.CharField(max_length=80, blank=True, null=True)

    marca = models.CharField(max_length=120, blank=True, null=True)
    modelo = models.CharField(max_length=120, blank=True, null=True)
    numero_serie = models.CharField(max_length=120, blank=True, null=True)

    descripcion = models.TextField(blank=True, null=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Detalle de resguardo'
        verbose_name_plural = 'Detalles de resguardos'
        ordering = ['id']

    def __str__(self):
        return f'{self.cantidad} - {self.nombre_articulo}'


class CierreResguardoTrabajador(models.Model):

    resguardo = models.ForeignKey(
        ResguardoTrabajador,
        on_delete=models.PROTECT,
        related_name="cierres",
    )

    fecha_cierre = models.DateField(
        default=timezone.now,
        verbose_name="Fecha de cierre",
    )

    recibido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="resguardos_recibidos",
        verbose_name="Recibido / confirmado por",
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
        verbose_name="Observaciones generales",
    )

    evidencia = models.FileField(
        upload_to="recursos_humanos/resguardos/cierres/",
        blank=True,
        null=True,
        verbose_name="Evidencia general del cierre",
    )

    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Cierre de resguardo"
        verbose_name_plural = "Cierres de resguardos"
        ordering = ["-fecha_cierre", "-id"]

    def __str__(self):
        return f"Cierre resguardo #{self.resguardo_id}"


class DetalleCierreResguardoTrabajador(models.Model):

    class Resultado(models.TextChoices):
        DEVUELTO = "DEVUELTO", "Devuelto"
        FIN_VIDA_USO = "FIN_VIDA_USO", "Fin de vida por uso"
        DANADO = "DANADO", "Dañado"
        EXTRAVIADO = "EXTRAVIADO", "Extraviado"
        CANCELADO = "CANCELADO", "Cancelado"

    class Causa(models.TextChoices):
        DEVOLUCION_NORMAL = (
            "DEVOLUCION_NORMAL",
            "Devolución normal",
        )
        DESGASTE_NORMAL = (
            "DESGASTE_NORMAL",
            "Desgaste normal por uso",
        )
        ACCIDENTE_OPERATIVO = (
            "ACCIDENTE_OPERATIVO",
            "Accidente operativo",
        )
        DESCUIDO = (
            "DESCUIDO",
            "Descuido",
        )
        USO_INADECUADO = (
            "USO_INADECUADO",
            "Uso inadecuado",
        )
        DANIO_INTENCIONAL = (
            "DANIO_INTENCIONAL",
            "Daño intencional",
        )
        EXTRAVIO = (
            "EXTRAVIO",
            "Pérdida o extravío",
        )
        POR_DETERMINAR = (
            "POR_DETERMINAR",
            "Por determinar",
        )
        OTRA = "OTRA", "Otra"


    class Responsabilidad(models.TextChoices):
        NO_APLICA = (
            "NO_APLICA",
            "No aplica",
        )
        POR_DETERMINAR = (
            "POR_DETERMINAR",
            "Por determinar",
        )
        SIN_RESPONSABILIDAD_ATRIBUIDA = (
            "SIN_RESPONSABILIDAD_ATRIBUIDA",
            "Sin responsabilidad atribuida",
        )
        TRABAJADOR = (
            "TRABAJADOR",
            "Responsabilidad del trabajador",
        )
        TERCERO = (
            "TERCERO",
            "Responsabilidad de tercero",
        )
        COMPARTIDA = (
            "COMPARTIDA",
            "Responsabilidad compartida",
        )

    cierre = models.ForeignKey(
        CierreResguardoTrabajador,
        on_delete=models.CASCADE,
        related_name="detalles",
    )

    detalle_resguardo = models.ForeignKey(
        DetalleResguardoTrabajador,
        on_delete=models.PROTECT,
        related_name="detalles_cierre",
    )

    cantidad = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=1,
        verbose_name="Cantidad",
    )

    resultado = models.CharField(
        max_length=20,
        choices=Resultado.choices,
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
    )

    evidencia = models.FileField(
        upload_to="recursos_humanos/resguardos/cierres/detalles/",
        blank=True,
        null=True,
    )
    causa = models.CharField(
        max_length=40,
        choices=Causa.choices,
        default=Causa.POR_DETERMINAR,
        verbose_name="Causa",
    )

    recibido_fisicamente = models.BooleanField(
        default=False,
        verbose_name="Recibido físicamente",
    )

    responsabilidad = models.CharField(
        max_length=40,
        choices=Responsabilidad.choices,
        default=Responsabilidad.POR_DETERMINAR,
        verbose_name="Responsabilidad",
    )

    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Detalle de cierre de resguardo"
        verbose_name_plural = "Detalles de cierre de resguardo"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="rrhh_cierre_resguardo_cantidad_positiva",
            ),
        ]

    def __str__(self):
        return (
            f"{self.cantidad} - "
            f"{self.detalle_resguardo.nombre_articulo} - "
            f"{self.get_resultado_display()}"
        )


class ResguardoColectivo(models.Model):
    """Resguardo emitido para un área o grupo de personas."""

    class TipoGrupo(models.TextChoices):
        AREA = "AREA", "Área"
        GRUPO_PERSONALIZADO = "GRUPO_PERSONALIZADO", "Grupo personalizado"
        PERSONAL_EXTERNO = "PERSONAL_EXTERNO", "Personal externo"

    class EstadoResguardo(models.TextChoices):
        BORRADOR = "BORRADOR", "Borrador"
        GENERADO = "GENERADO", "Generado"
        ACTIVO = "ACTIVO", "Activo"
        CANCELADO = "CANCELADO", "Cancelado"
        CERRADO = "CERRADO", "Cerrado"

    class ModalidadUso(models.TextChoices):
        USO_COMPARTIDO = "USO_COMPARTIDO", "Uso compartido"
        ASIGNACION_INDIVIDUAL = "ASIGNACION_INDIVIDUAL", "Asignación individual"

    empresa = models.ForeignKey(
        Empresa,
        on_delete=models.PROTECT,
        related_name="resguardos_colectivos",
        verbose_name="Empresa propietaria",
    )
    tipo_grupo = models.CharField(
        max_length=30,
        choices=TipoGrupo.choices,
    )
    area = models.ForeignKey(
        Area,
        on_delete=models.PROTECT,
        related_name="resguardos_colectivos",
        blank=True,
        null=True,
    )
    nombre_grupo = models.CharField(
        max_length=180,
        blank=True,
        verbose_name="Nombre del grupo",
    )
    plantilla = models.ForeignKey(
        PlantillaDocumento,
        on_delete=models.PROTECT,
        related_name="resguardos_colectivos_generados",
        blank=True,
        null=True,
    )
    responsable_entrega = models.CharField(
        max_length=180,
        blank=True,
    )
    fecha_entrega = models.DateField()
    modalidad_uso = models.CharField(
        max_length=30,
        choices=ModalidadUso.choices,
        default=ModalidadUso.USO_COMPARTIDO,
        verbose_name="Modalidad del resguardo",
    )
    estado = models.CharField(
        max_length=30,
        choices=EstadoResguardo.choices,
        default=EstadoResguardo.BORRADOR,
    )
    documento_generado = models.FileField(
        upload_to="recursos_humanos/resguardos_colectivos/generados/",
        blank=True,
        null=True,
    )
    documento_firmado = models.FileField(
        upload_to="recursos_humanos/resguardos_colectivos/firmados/",
        blank=True,
        null=True,
    )
    fecha_firma = models.DateField(blank=True, null=True)
    evidencia_fotografica_1 = models.ImageField(
        upload_to="recursos_humanos/resguardos_colectivos/evidencias/",
        blank=True,
        null=True,
    )
    evidencia_fotografica_2 = models.ImageField(
        upload_to="recursos_humanos/resguardos_colectivos/evidencias/",
        blank=True,
        null=True,
    )
    evidencia_fotografica_3 = models.ImageField(
        upload_to="recursos_humanos/resguardos_colectivos/evidencias/",
        blank=True,
        null=True,
    )
    observaciones = models.TextField(blank=True)
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Resguardo colectivo"
        verbose_name_plural = "Resguardos colectivos"
        ordering = ["-fecha_entrega", "-id"]
        indexes = [
            models.Index(
                fields=["estado", "fecha_entrega"],
                name="rrhh_res_col_estado_fecha",
            ),
        ]

    def clean(self):
        super().clean()
        if self.tipo_grupo == self.TipoGrupo.AREA and not self.area_id:
            raise ValidationError({"area": "Selecciona el área responsable."})
        if self.tipo_grupo != self.TipoGrupo.AREA and not self.nombre_grupo.strip():
            raise ValidationError(
                {"nombre_grupo": "Indica el nombre del grupo responsable."}
            )

    @property
    def nombre_colectivo(self):
        if self.tipo_grupo == self.TipoGrupo.AREA and self.area_id:
            return self.area.nombre
        return self.nombre_grupo

    def __str__(self):
        return f"Resguardo colectivo #{self.pk} - {self.nombre_colectivo}"


class ParticipanteResguardoColectivo(models.Model):
    """Persona incluida en el documento; conserva una instantánea de su nombre."""
    class EstadoParticipante(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de activación"
        ACTIVO = "ACTIVO", "Activo en el resguardo"
        SALIO = "SALIO", "Salió del grupo"
        CANCELADO = "CANCELADO", "Cancelado"

    estado = models.CharField(
        max_length=20,
        choices=EstadoParticipante.choices,
        default=EstadoParticipante.PENDIENTE,
        verbose_name="Estado en el resguardo",
    )

    resguardo = models.ForeignKey(
        ResguardoColectivo,
        on_delete=models.CASCADE,
        related_name="participantes",
    )
    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name="participaciones_resguardos_colectivos",
        blank=True,
        null=True,
    )
    persona_operativa = models.ForeignKey(
        PersonaOperativa,
        on_delete=models.PROTECT,
        related_name="participaciones_resguardos_colectivos",
        blank=True,
        null=True,
    )
    nombre_externo = models.CharField(max_length=220, blank=True)
    empresa_externa = models.CharField(max_length=180, blank=True)
    nombre_snapshot = models.CharField(
        max_length=220,
        editable=False,
        verbose_name="Nombre al momento de la entrega",
    )
    area_snapshot = models.CharField(
        max_length=180,
        blank=True,
        editable=False,
        verbose_name="Área al momento de la entrega",
    )
    orden = models.PositiveIntegerField(default=1)
    observaciones = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Participante de resguardo colectivo"
        verbose_name_plural = "Participantes de resguardos colectivos"
        ordering = ["orden", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(trabajador__isnull=False)
                    | models.Q(persona_operativa__isnull=False)
                    | ~models.Q(nombre_externo="")
                ),
                name="rrhh_res_col_participante_origen",
            ),
            models.UniqueConstraint(
                fields=["resguardo", "trabajador"],
                name="rrhh_res_col_trabajador_unico",
            ),
            models.UniqueConstraint(
                fields=["resguardo", "persona_operativa"],
                name="rrhh_res_col_persona_unica",
            ),
        ]

    def clean(self):
        super().clean()
        if self.nombre_externo.strip() and (self.trabajador_id or self.persona_operativa_id):
            raise ValidationError(
                "Selecciona una identidad registrada o captura una persona externa, no ambos."
            )
        if not self.trabajador_id and not self.persona_operativa_id and not self.nombre_externo.strip():
            raise ValidationError("Selecciona o captura una persona participante.")
        if self.trabajador_id and self.persona_operativa_id:
            if self.persona_operativa.trabajador_id != self.trabajador_id:
                raise ValidationError("El trabajador y la identidad operativa no corresponden.")
        if self.trabajador_id and self.resguardo_id:
            if (
                self.resguardo.tipo_grupo == ResguardoColectivo.TipoGrupo.AREA
                and self.trabajador.area_id != self.resguardo.area_id
            ):
                raise ValidationError(
                    {"trabajador": "El trabajador no pertenece al área del resguardo."}
                )
        if (
            self.resguardo_id
            and self.resguardo.tipo_grupo == ResguardoColectivo.TipoGrupo.AREA
            and not (self.trabajador_id or self.persona_operativa_id)
        ):
            raise ValidationError(
                {"trabajador": "Los resguardos por área requieren trabajadores registrados."}
            )

    def preparar_snapshot(self):
        if self.pk and self.nombre_snapshot:
            return
        if self.persona_operativa_id:
            self.nombre_snapshot = self.persona_operativa.nombre_completo
            self.area_snapshot = self.persona_operativa.area.nombre if self.persona_operativa.area else ""
        elif self.trabajador_id:
            self.nombre_snapshot = self.trabajador.nombre_completo
            self.area_snapshot = self.trabajador.area.nombre if self.trabajador.area_id else ""
        else:
            self.nombre_snapshot = self.nombre_externo.strip()

    def save(self, *args, **kwargs):
        self.preparar_snapshot()
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre_snapshot


class DetalleResguardoColectivo(models.Model):
    class ModalidadUso(models.TextChoices):
        USO_COMPARTIDO = "USO_COMPARTIDO", "Uso compartido"
        ASIGNACION_INDIVIDUAL = (
            "ASIGNACION_INDIVIDUAL",
            "Asignación individual",
        )

    resguardo = models.ForeignKey(
        ResguardoColectivo,
        on_delete=models.CASCADE,
        related_name="detalles",
    )
    tipo_articulo = models.CharField(
        max_length=120,
        verbose_name="Tipo de artículo",
    )
    tipo_control = models.CharField(
        max_length=30,
        choices=DetalleResguardoTrabajador.TipoControl.choices,
        default=DetalleResguardoTrabajador.TipoControl.POR_CLASIFICAR,
    )
    modalidad_uso = models.CharField(
        max_length=30,
        choices=ModalidadUso.choices,
    )
    nombre_articulo = models.CharField(max_length=180)
    cantidad = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    talla = models.CharField(max_length=80, blank=True)
    color = models.CharField(max_length=80, blank=True)
    marca = models.CharField(max_length=120, blank=True)
    modelo = models.CharField(max_length=120, blank=True)
    numero_serie = models.CharField(max_length=120, blank=True)
    descripcion = models.TextField(blank=True)
    evidencia_entrega = models.ImageField(
        upload_to="recursos_humanos/resguardos_colectivos/articulos/",
        blank=True,
        null=True,
        verbose_name="Fotografía del artículo compartido",
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Detalle de resguardo colectivo"
        verbose_name_plural = "Detalles de resguardos colectivos"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="rrhh_res_col_cantidad_positiva",
            ),
        ]

    def clean(self):
        super().clean()
        if self.resguardo_id:
            if self.modalidad_uso != self.resguardo.modalidad_uso:
                raise ValidationError(
                    {"modalidad_uso": "La modalidad debe coincidir con la del resguardo."}
                )
            duplicado = self.resguardo.detalles.exclude(pk=self.pk).exists()
            if duplicado:
                raise ValidationError(
                    "Cada resguardo colectivo solo puede contener un tipo de artículo."
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.cantidad} - {self.nombre_articulo}"


class AsignacionDetalleResguardoColectivo(models.Model):
    """Relaciona una unidad o cantidad identificable con un participante."""
    class EstadoAsignacion(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de entrega"
        ACTIVA = "ACTIVA", "Activa"
        PARCIAL = "PARCIAL", "Parcialmente resuelta"
        CERRADA = "CERRADA", "Cerrada"
        CANCELADA = "CANCELADA", "Cancelada"

    estado = models.CharField(
        max_length=20,
        choices=EstadoAsignacion.choices,
        default=EstadoAsignacion.PENDIENTE,
        verbose_name="Estado de la asignación",
    )

    detalle = models.ForeignKey(
        DetalleResguardoColectivo,
        on_delete=models.CASCADE,
        related_name="asignaciones",
    )
    participante = models.ForeignKey(
        ParticipanteResguardoColectivo,
        on_delete=models.PROTECT,
        related_name="asignaciones",
    )
    asignacion_origen = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="reposiciones",
        blank=True,
        null=True,
        verbose_name="Asignación que origina esta reposición",
    )
    identificador = models.CharField(
        max_length=120,
        blank=True,
        verbose_name="Etiqueta o identificador",
    )
    cantidad = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    observaciones = models.TextField(blank=True)
    talla = models.CharField(max_length=80, blank=True)
    color = models.CharField(max_length=80, blank=True)
    marca = models.CharField(max_length=120, blank=True)
    modelo = models.CharField(max_length=120, blank=True)
    numero_serie = models.CharField(max_length=120, blank=True)
    descripcion = models.TextField(blank=True)
    evidencia_entrega = models.ImageField(
        upload_to="recursos_humanos/resguardos_colectivos/asignaciones/",
        blank=True,
        null=True,
        verbose_name="Fotografía del artículo asignado",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Asignación de artículo colectivo"
        verbose_name_plural = "Asignaciones de artículos colectivos"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="rrhh_res_col_asig_cantidad_pos",
            ),
            models.UniqueConstraint(
                fields=["detalle", "participante", "identificador"],
                name="rrhh_res_col_asignacion_unica",
            ),
        ]

    def clean(self):
        super().clean()
        if self.detalle_id and self.participante_id:
            if self.detalle.resguardo_id != self.participante.resguardo_id:
                raise ValidationError(
                    "El artículo y el participante deben pertenecer al mismo resguardo."
                )
            if self.asignacion_origen_id:
                if self.asignacion_origen.detalle_id != self.detalle_id:
                    raise ValidationError(
                        {
                            "asignacion_origen": (
                                "La asignación de origen debe pertenecer "
                                "al mismo artículo."
                            )
                        }
                    )

                if (
                    self.asignacion_origen.participante_id
                    != self.participante_id
                ):
                    raise ValidationError(
                        {
                            "asignacion_origen": (
                                "La reposición debe conservar al participante "
                                "de la asignación original."
                            )
                        }
                    )
            if (
                self.detalle.modalidad_uso
                != DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
            ):
                raise ValidationError(
                    "Solo los artículos de asignación individual se reparten por persona."
                )

            try:
                cantidad_detalle = Decimal(str(self.detalle.cantidad or "0"))
                cantidad_propia = Decimal(str(self.cantidad or "0"))
            except (InvalidOperation, TypeError, ValueError):
                raise ValidationError(
                    {"cantidad": "La cantidad indicada no es válida."}
                )

            estados_vigentes = {
                self.EstadoAsignacion.PENDIENTE,
                self.EstadoAsignacion.ACTIVA,
                self.EstadoAsignacion.PARCIAL,
            }
            tipos_resolutivos = {
                "DEVOLUCION",
                "FIN_VIDA_USO",
                "DANADO",
                "EXTRAVIADO",
            }

            cantidad_vigente = Decimal("0")
            asignaciones = self.detalle.asignaciones.exclude(pk=self.pk)

            for asignacion in asignaciones:
                if asignacion.estado not in estados_vigentes:
                    continue

                cantidad_resuelta = (
                    asignacion.movimientos
                    .filter(tipo_movimiento__in=tipos_resolutivos)
                    .aggregate(total=models.Sum("cantidad"))
                    .get("total")
                    or Decimal("0")
                )
                pendiente = Decimal(str(asignacion.cantidad)) - cantidad_resuelta
                cantidad_vigente += max(pendiente, Decimal("0"))

            if self.estado in estados_vigentes:
                cantidad_resuelta_propia = Decimal("0")
                if self.pk:
                    cantidad_resuelta_propia = (
                        self.movimientos
                        .filter(tipo_movimiento__in=tipos_resolutivos)
                        .aggregate(total=models.Sum("cantidad"))
                        .get("total")
                        or Decimal("0")
                    )
                cantidad_vigente += max(
                    cantidad_propia - cantidad_resuelta_propia,
                    Decimal("0"),
                )

            if cantidad_vigente > cantidad_detalle:
                raise ValidationError(
                    {
                        "cantidad": (
                            "La suma de asignaciones vigentes supera la "
                            "cantidad disponible del artículo."
                        )
                    }
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        etiqueta = f" ({self.identificador})" if self.identificador else ""
        return f"{self.detalle.nombre_articulo}{etiqueta} - {self.participante}"


class MovimientoParticipanteResguardoColectivo(models.Model):

    class TipoMovimiento(models.TextChoices):
        INCORPORACION = (
            "INCORPORACION",
            "Incorporación al grupo",
        )
        SALIDA_RENUNCIA = (
            "SALIDA_RENUNCIA",
            "Salida por renuncia",
        )
        SALIDA_BAJA = (
            "SALIDA_BAJA",
            "Salida por baja laboral",
        )
        CAMBIO_AREA = (
            "CAMBIO_AREA",
            "Salida por cambio de área",
        )
        SALIDA_GRUPO = (
            "SALIDA_GRUPO",
            "Salida del grupo",
        )
        REINCORPORACION = (
            "REINCORPORACION",
            "Reincorporación al grupo",
        )

    participante = models.ForeignKey(
        ParticipanteResguardoColectivo,
        on_delete=models.PROTECT,
        related_name="movimientos",
    )

    tipo_movimiento = models.CharField(
        max_length=30,
        choices=TipoMovimiento.choices,
    )

    fecha_movimiento = models.DateField(
        default=timezone.now,
        verbose_name="Fecha del movimiento",
    )

    observaciones = models.TextField(
        blank=True,
    )

    evidencia = models.FileField(
        upload_to=(
            "recursos_humanos/"
            "resguardos_colectivos/"
            "movimientos_participantes/"
        ),
        blank=True,
        null=True,
    )

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="movimientos_participantes_resguardo_colectivo",
    )

    creado_en = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        verbose_name = "Movimiento de participante de resguardo colectivo"
        verbose_name_plural = "Movimientos de participantes de resguardo colectivo"
        ordering = ["-fecha_movimiento", "-id"]

    def __str__(self):
        return (
            f"{self.participante.nombre_snapshot} - "
            f"{self.get_tipo_movimiento_display()}"
        )

class MovimientoArticuloResguardoColectivo(models.Model):

    class TipoMovimiento(models.TextChoices):
        ENTREGA = (
            "ENTREGA",
            "Entrega",
        )
        DEVOLUCION = (
            "DEVOLUCION",
            "Devolución",
        )
        FIN_VIDA_USO = (
            "FIN_VIDA_USO",
            "Fin de vida por uso",
        )
        DANADO = (
            "DANADO",
            "Dañado",
        )
        EXTRAVIADO = (
            "EXTRAVIADO",
            "Extraviado",
        )
        REPOSICION = (
            "REPOSICION",
            "Reposición",
        )

    detalle = models.ForeignKey(
        DetalleResguardoColectivo,
        on_delete=models.PROTECT,
        related_name="movimientos",
    )

    asignacion = models.ForeignKey(
        AsignacionDetalleResguardoColectivo,
        on_delete=models.PROTECT,
        related_name="movimientos",
        blank=True,
        null=True,
    )

    tipo_movimiento = models.CharField(
        max_length=30,
        choices=TipoMovimiento.choices,
    )

    cantidad = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=1,
    )

    fecha_movimiento = models.DateField(
        default=timezone.now,
        verbose_name="Fecha del movimiento",
    )

    causa = models.CharField(
        max_length=40,
        choices=DetalleCierreResguardoTrabajador.Causa.choices,
        default=DetalleCierreResguardoTrabajador.Causa.POR_DETERMINAR,
    )

    recibido_fisicamente = models.BooleanField(
        default=False,
        verbose_name="Recibido físicamente",
    )

    responsabilidad = models.CharField(
        max_length=40,
        choices=DetalleCierreResguardoTrabajador.Responsabilidad.choices,
        default=(
            DetalleCierreResguardoTrabajador
            .Responsabilidad
            .POR_DETERMINAR
        ),
    )

    observaciones = models.TextField(
        blank=True,
    )

    evidencia = models.FileField(
        upload_to=(
            "recursos_humanos/"
            "resguardos_colectivos/"
            "movimientos_articulos/"
        ),
        blank=True,
        null=True,
    )

    movimiento_origen = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="movimientos_derivados",
        blank=True,
        null=True,
        help_text="Movimiento relacionado, por ejemplo una reposición.",
    )

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="movimientos_articulos_resguardo_colectivo",
    )

    creado_en = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        verbose_name = "Movimiento de artículo de resguardo colectivo"
        verbose_name_plural = "Movimientos de artículos de resguardo colectivo"
        ordering = ["-fecha_movimiento", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="rrhh_res_col_mov_cantidad_pos",
            ),
        ]

    def clean(self):
        super().clean()

        if self.asignacion_id:
            if self.asignacion.detalle_id != self.detalle_id:
                raise ValidationError(
                    "La asignación no pertenece al artículo indicado."
                )

        if (
            self.detalle_id
            and self.detalle.modalidad_uso
            == DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
            and not self.asignacion_id
        ):
            raise ValidationError(
                "Los artículos de asignación individual requieren "
                "indicar la asignación correspondiente."
            )

        if (
            self.detalle_id
            and self.detalle.modalidad_uso
            == DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO
            and self.asignacion_id
        ):
            raise ValidationError(
                "Los artículos de uso compartido no deben tener "
                "una asignación individual."
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.detalle.nombre_articulo} - "
            f"{self.get_tipo_movimiento_display()} - "
            f"{self.cantidad}"
        )

class SolicitudVacaciones(models.Model):

    class EstadoSolicitud(models.TextChoices):
        SOLICITADA = 'SOLICITADA', 'Solicitada'
        APROBADA = 'APROBADA', 'Aprobada'
        RECHAZADA = 'RECHAZADA', 'Rechazada'
        CANCELADA = 'CANCELADA', 'Cancelada'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='solicitudes_vacaciones'
    )

    fecha_solicitud = models.DateField(default=timezone.now)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    fecha_reintegro = models.DateField(blank=True, null=True)

    dias_solicitados = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=1
    )

    periodo_anual_inicio = models.DateField(
        blank=True,
        null=True,
        verbose_name='Inicio del periodo anual'
    )

    periodo_anual_fin = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fin del periodo anual'
    )

    dias_disponibles_al_solicitar = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0
    )

    dias_usados_al_solicitar = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0
    )

    dias_restantes_al_solicitar = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0
    )

    motivo = models.TextField(blank=True, null=True)

    estado = models.CharField(
        max_length=30,
        choices=EstadoSolicitud.choices,
        default=EstadoSolicitud.SOLICITADA
    )

    autorizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='vacaciones_autorizadas'
    )

    fecha_autorizacion = models.DateField(blank=True, null=True)
    observacion_direccion = models.TextField(blank=True, null=True)

    documento_generado = models.FileField(
        upload_to='recursos_humanos/vacaciones/generados/',
        blank=True,
        null=True
    )

    documento_firmado = models.FileField(
        upload_to='recursos_humanos/vacaciones/firmados/',
        blank=True,
        null=True
    )

    fecha_firma = models.DateField(blank=True, null=True)

    observaciones_rh = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Solicitud de vacaciones'
        verbose_name_plural = 'Solicitudes de vacaciones'
        ordering = ['-fecha_solicitud', '-id']
        indexes = [
            models.Index(fields=['fecha_inicio', 'fecha_fin']),
            models.Index(fields=['estado']),
            models.Index(fields=['activo']),
        ]

    def __str__(self):
        return f'{self.trabajador.nombre_completo} - {self.fecha_inicio}'

    @property
    def rango_fechas(self):
        if self.fecha_inicio == self.fecha_fin:
            return self.fecha_inicio.strftime('%d/%m/%Y')

        return f'{self.fecha_inicio.strftime("%d/%m/%Y")} al {self.fecha_fin.strftime("%d/%m/%Y")}'

    def clean(self):
        errores = {}

        if self.fecha_inicio and self.fecha_fin:
            if self.fecha_fin < self.fecha_inicio:
                errores['fecha_fin'] = 'La fecha final no puede ser menor que la fecha inicial.'

        if self.fecha_inicio:
            hoy = timezone.now().date()
            if self.fecha_inicio < hoy and self.estado == self.EstadoSolicitud.SOLICITADA:
                errores['fecha_inicio'] = 'No se permiten solicitudes de vacaciones retroactivas.'

        if self.estado in ("SOLICITADA", "APROBADA") and self.activo:
            from .services.permisos_laborales_service import bloquear_permiso_en_rango
            bloquear_permiso_en_rango(self.trabajador_id, self.fecha_inicio, self.fecha_fin)

        if errores:
            raise ValidationError(errores)

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self.trabajador_id:
            Trabajador.objects.select_for_update().get(pk=self.trabajador_id)
        self.full_clean()
        super().save(*args, **kwargs)


class BajaTrabajador(models.Model):

    class AlcanceCancelacion(models.TextChoices):
        CORRECCION_ADMINISTRATIVA = (
            'CORRECCION_ADMINISTRATIVA',
            'Cancelar sólo esta baja para corregirla',
        )
        DESISTIMIENTO_RENUNCIA = (
            'DESISTIMIENTO_RENUNCIA',
            'Cancelar todo el proceso de renuncia',
        )

    class TipoBaja(models.TextChoices):
        RENUNCIA_VOLUNTARIA = 'RENUNCIA_VOLUNTARIA', 'Renuncia voluntaria'
        DESPIDO = 'DESPIDO', 'Despido'
        TERMINO_CONTRATO = 'TERMINO_CONTRATO', 'Término de contrato'

    class EstadoBaja(models.TextChoices):
        REGISTRADA = 'REGISTRADA', 'Registrada'
        CONFIRMADA = 'CONFIRMADA', 'Confirmada'
        CANCELADA = 'CANCELADA', 'Cancelada'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='bajas_laborales'
    )

    renuncia_origen = models.ForeignKey(
        RenunciaVoluntaria,
        on_delete=models.PROTECT,
        related_name='bajas_laborales_origen',
        blank=True,
        null=True,
        verbose_name='Renuncia que originó la baja',
    )

    tipo_baja = models.CharField(
        max_length=40,
        choices=TipoBaja.choices
    )

    fecha_baja = models.DateField(
        verbose_name='Fecha de baja'
    )

    motivo = models.TextField(
        verbose_name='Motivo de baja'
    )

    documento_baja = models.FileField(
        upload_to='recursos_humanos/bajas/documentos/',
        verbose_name='Documento de baja / finiquito / renuncia',
        blank=True,
        null=True
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoBaja.choices,
        default=EstadoBaja.REGISTRADA
    )

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='bajas_registradas'
    )

    confirmado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='bajas_confirmadas'
    )

    fecha_confirmacion = models.DateTimeField(
        blank=True,
        null=True
    )

    cancelado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='bajas_canceladas'
    )

    fecha_cancelacion = models.DateTimeField(
        blank=True,
        null=True
    )

    alcance_cancelacion = models.CharField(
        max_length=40,
        choices=AlcanceCancelacion.choices,
        blank=True,
        null=True,
    )

    motivo_cancelacion = models.TextField(blank=True, null=True)

    observaciones = models.TextField(
        blank=True,
        null=True
    )

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Baja laboral'
        verbose_name_plural = 'Bajas laborales'
        ordering = ['-fecha_baja', '-id']
        indexes = [
            models.Index(fields=['fecha_baja']),
            models.Index(fields=['estado']),
            models.Index(fields=['tipo_baja']),
            models.Index(fields=['activo']),
        ]

    def __str__(self):
        return f'{self.trabajador.nombre_completo} - {self.get_tipo_baja_display()}'

    def clean(self):
        errores = {}

        if self.renuncia_origen_id:
            if self.tipo_baja != self.TipoBaja.RENUNCIA_VOLUNTARIA:
                errores['tipo_baja'] = (
                    'Una baja vinculada con renuncia debe ser de tipo renuncia voluntaria.'
                )
            if (
                self.trabajador_id
                and self.renuncia_origen.trabajador_id != self.trabajador_id
            ):
                errores['renuncia_origen'] = (
                    'La renuncia y la baja deben pertenecer al mismo trabajador.'
                )

        if self.trabajador_id:
            baja_existente = BajaTrabajador.objects.filter(
                trabajador=self.trabajador,
                estado__in=[
                    self.EstadoBaja.REGISTRADA,
                    self.EstadoBaja.CONFIRMADA,
                ],
                activo=True
            )

            if self.pk:
                baja_existente = baja_existente.exclude(pk=self.pk)

            if baja_existente.exists():
                errores['trabajador'] = 'Este trabajador ya tiene una baja registrada o confirmada.'

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ConstanciaLaboral(models.Model):

    class EstadoConstancia(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        GENERADA = 'GENERADA', 'Generada'
        ENTREGADA = 'ENTREGADA', 'Entregada'
        CANCELADA = 'CANCELADA', 'Cancelada'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='constancias_laborales'
    )

    plantilla = models.ForeignKey(
        PlantillaDocumento,
        on_delete=models.PROTECT,
        related_name='constancias_generadas',
        blank=True,
        null=True
    )

    fecha_emision = models.DateField()

    destinatario = models.CharField(
        max_length=180,
        blank=True,
        null=True,
        help_text='Ejemplo: A quien corresponda'
    )

    motivo = models.TextField(
        blank=True,
        null=True,
        help_text='Motivo o uso de la constancia, si aplica.'
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoConstancia.choices,
        default=EstadoConstancia.BORRADOR
    )

    documento_generado = models.FileField(
        upload_to='recursos_humanos/constancias/generadas/',
        blank=True,
        null=True
    )

    documento_firmado = models.FileField(
        upload_to='recursos_humanos/constancias/firmadas/',
        blank=True,
        null=True
    )

    fecha_entrega = models.DateField(blank=True, null=True)

    observaciones = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Constancia laboral'
        verbose_name_plural = 'Constancias laborales'
        ordering = ['-fecha_emision', '-id']

    def __str__(self):
        return f'Constancia #{self.id} - {self.trabajador.nombre_completo}'

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class IncapacidadTrabajador(models.Model):
    class TipoIncapacidad(models.TextChoices):
        ENFERMEDAD_GENERAL = 'ENFERMEDAD_GENERAL', 'Enfermedad general'
        RIESGO_TRABAJO = 'RIESGO_TRABAJO', 'Riesgo de trabajo'
        MATERNIDAD = 'MATERNIDAD', 'Maternidad'
        OTRO = 'OTRO', 'Otro'

    class Estado(models.TextChoices):
        REGISTRADA = 'REGISTRADA', 'Registrada'
        CANCELADA = 'CANCELADA', 'Cancelada'

    class EstadoReincorporacion(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente de confirmar'
        REINCORPORADO = 'REINCORPORADO', 'Se reincorporó'
        NO_REINCORPORADO = 'NO_REINCORPORADO', 'No se reincorporó'
        NO_APLICA = 'NO_APLICA', 'No aplica'

    trabajador = models.ForeignKey(
        'Trabajador',
        on_delete=models.PROTECT,
        related_name='incapacidades'
    )

    tipo = models.CharField(
        max_length=40,
        choices=TipoIncapacidad.choices,
        default=TipoIncapacidad.ENFERMEDAD_GENERAL
    )

    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    dias = models.PositiveIntegerField(default=1)

    folio = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name='Folio / número de incapacidad'
    )

    comprobante = models.FileField(
        upload_to='rh/incapacidades/%Y/%m/',
        blank=True,
        null=True
    )

    observaciones = models.TextField(blank=True, null=True)

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.REGISTRADA
    )

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='incapacidades_registradas'
    )

    estado_reincorporacion = models.CharField(
        max_length=30,
        choices=EstadoReincorporacion.choices,
        default=EstadoReincorporacion.PENDIENTE,
    )
    fecha_reincorporacion = models.DateField(blank=True, null=True)
    observaciones_reincorporacion = models.TextField(blank=True, null=True)
    reincorporacion_confirmada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='reincorporaciones_incapacidad_confirmadas',
    )
    fecha_confirmacion_reincorporacion = models.DateTimeField(blank=True, null=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Incapacidad'
        verbose_name_plural = 'Incapacidades'
        ordering = ['-fecha_inicio', '-creado_en']

    def __str__(self):
        return f'{self.trabajador} - {self.fecha_inicio} a {self.fecha_fin}'

    def clean(self):
        if self.fecha_inicio and self.fecha_fin:
            if self.fecha_fin < self.fecha_inicio:
                raise ValidationError('La fecha de término no puede ser menor que la fecha de inicio.')
        if self.estado == "REGISTRADA":
            from .services.permisos_laborales_service import bloquear_permiso_en_rango
            bloquear_permiso_en_rango(self.trabajador_id, self.fecha_inicio, self.fecha_fin)

    def calcular_dias(self):
        if self.fecha_inicio and self.fecha_fin:
            return (self.fecha_fin - self.fecha_inicio).days + 1
        return 1

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self.trabajador_id:
            Trabajador.objects.select_for_update().get(pk=self.trabajador_id)
        self.full_clean()
        self.dias = self.calcular_dias()
        super().save(*args, **kwargs)

class HorarioLaboral(models.Model):
    nombre = models.CharField(max_length=150)
    descripcion = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Horario laboral'
        verbose_name_plural = 'Horarios laborales'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class DetalleHorarioLaboral(models.Model):
    class DiaSemana(models.IntegerChoices):
        LUNES = 1, 'Lunes'
        MARTES = 2, 'Martes'
        MIERCOLES = 3, 'Miércoles'
        JUEVES = 4, 'Jueves'
        VIERNES = 5, 'Viernes'
        SABADO = 6, 'Sábado'
        DOMINGO = 7, 'Domingo'

    horario = models.ForeignKey(
        HorarioLaboral,
        on_delete=models.CASCADE,
        related_name='detalles'
    )

    dia_semana = models.PositiveSmallIntegerField(
        choices=DiaSemana.choices
    )

    labora = models.BooleanField(default=True)

    hora_entrada = models.TimeField(blank=True, null=True)
    hora_salida = models.TimeField(blank=True, null=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Detalle de horario laboral'
        verbose_name_plural = 'Detalles de horarios laborales'
        ordering = ['dia_semana']
        unique_together = ('horario', 'dia_semana')

    def __str__(self):
        return f'{self.horario.nombre} - {self.get_dia_semana_display()}'

class ImportacionAsistencia(models.Model):
    ESTADO_CHOICES = [
        ('PENDIENTE', 'Pendiente'),
        ('PROCESADO', 'Procesado'),
        ('CON_ERRORES', 'Con errores'),
        ('FALLIDO', 'Fallido'),
    ]

    archivo = models.FileField(upload_to='recursos_humanos/asistencias/importaciones/')
    nombre_archivo_original = models.CharField(max_length=255)
    fecha_importacion = models.DateTimeField(auto_now_add=True)

    usuario_importo = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='importaciones_asistencia'
    )

    periodo_inicio = models.DateField(null=True, blank=True)
    periodo_fin = models.DateField(null=True, blank=True)

    total_registros = models.PositiveIntegerField(default=0)
    registros_procesados = models.PositiveIntegerField(default=0)
    registros_con_error = models.PositiveIntegerField(default=0)
    registros_sin_trabajador = models.PositiveIntegerField(default=0)
    registros_incompletos = models.PositiveIntegerField(default=0)

    estado = models.CharField(
        max_length=20,
        choices=ESTADO_CHOICES,
        default='PENDIENTE'
    )

    observaciones = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = 'Importación de asistencia'
        verbose_name_plural = 'Importaciones de asistencia'
        ordering = ['-fecha_importacion']

    def __str__(self):
        return f'{self.nombre_archivo_original} - {self.get_estado_display()}'


class PermisoLaboral(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de autorización"
        AUTORIZADO = "AUTORIZADO", "Autorizado sin goce"
        CANCELADO = "CANCELADO", "Cancelado"

    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name="permisos_laborales")
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    motivo = models.TextField()
    observaciones = models.TextField(blank=True)
    evidencia = models.FileField(upload_to="recursos_humanos/permisos/", blank=True)
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.PENDIENTE)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="permisos_laborales_registrados")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-creado_en"]
        constraints = [models.CheckConstraint(condition=models.Q(fecha_fin__gte=models.F("fecha_inicio")), name="rh_permiso_rango_valido")]

    def clean(self):
        from .services.permisos_laborales_service import validar_permiso
        if self.estado != self.Estado.CANCELADO and self.trabajador_id and self.fecha_inicio and self.fecha_fin:
            validar_permiso(self)


class MovimientoPermisoLaboral(models.Model):
    permiso = models.ForeignKey(PermisoLaboral, on_delete=models.PROTECT, related_name="movimientos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    estado = models.CharField(max_length=15, choices=PermisoLaboral.Estado.choices)
    observaciones = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "pk"]


class AsistenciaDiaria(models.Model):
    permiso_sin_goce = models.ForeignKey(PermisoLaboral, null=True, blank=True, on_delete=models.PROTECT)
    estado_previo_permiso = models.CharField(max_length=35, blank=True)
    ESTADO_CHOICES = [
        ('COMPLETA', 'Completa'),
        ('RETARDO', 'Retardo'),
        ('SALIDA_ANTICIPADA', 'Salida anticipada'),
        ('RETARDO_Y_SALIDA_ANTICIPADA', 'Retardo y salida anticipada'),
        ('REGISTRO_INCOMPLETO', 'Registro incompleto'),
        ('SIN_HORARIO', 'Sin horario'),
        ('SIN_TRABAJADOR', 'Sin trabajador'),
        ('DESCANSO', 'Descanso'),
        ('FALTA', 'Falta'),
        ('PERMISO_SIN_GOCE', 'Permiso autorizado sin goce'),
        ('VACACIONES', 'Vacaciones'),
        ('INCAPACIDAD', 'Incapacidad'),
        ('NO_LABORABLE', 'No laborable'),
        ('DUPLICADO', 'Duplicado'),
        ('ERROR', 'Error'),
    ]

    importacion = models.ForeignKey(
        ImportacionAsistencia,
        on_delete=models.CASCADE,
        related_name='asistencias'
    )

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='asistencias_diarias'
    )

    id_biometrico = models.CharField(max_length=50)
    nombre_biometrico = models.CharField(max_length=255, blank=True, null=True)
    departamento_biometrico = models.CharField(max_length=150, blank=True, null=True)
    cargo_biometrico = models.CharField(max_length=150, blank=True, null=True)

    fecha = models.DateField()
    cantidad_checadas = models.PositiveIntegerField(default=0)
    checadas_raw = models.TextField(blank=True, null=True)

    hora_entrada = models.TimeField(null=True, blank=True)
    hora_salida = models.TimeField(null=True, blank=True)

    estado = models.CharField(
        max_length=35,
        choices=ESTADO_CHOICES,
        default='ERROR'
    )

    observaciones = models.TextField(blank=True, null=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Asistencia diaria'
        verbose_name_plural = 'Asistencias diarias'
        ordering = ['-fecha', 'trabajador__nombre']
        indexes = [
            models.Index(fields=['fecha']),
            models.Index(fields=['id_biometrico']),
            models.Index(fields=['estado']),
        ]

    def __str__(self):
        trabajador = self.trabajador.nombre_completo if self.trabajador else self.nombre_biometrico
        return f'{trabajador} - {self.fecha} - {self.get_estado_display()}'

    def save(self, *args, **kwargs):
        from .services.permisos_laborales_service import aplicar_permiso_asistencia
        aplicar_permiso_asistencia(self)
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"estado", "permiso_sin_goce", "estado_previo_permiso"}
        super().save(*args, **kwargs)


class DiaNoLaborable(models.Model):
    class Alcance(models.TextChoices):
        GLOBAL = 'GLOBAL', 'Empresa completa'
        TRABAJADORES = 'TRABAJADORES', 'Trabajadores seleccionados'

    TIPO_CHOICES = [
        ('FESTIVO_OFICIAL', 'Festivo oficial'),
        ('MEMORANDUM_INTERNO', 'Memorándum interno'),
        ('NO_LABORABLE_EMPRESA', 'No laborable de empresa'),
        ('SUSPENSION_GENERAL', 'Suspensión general'),
    ]

    nombre = models.CharField(max_length=150)
    tipo = models.CharField(max_length=30, choices=TIPO_CHOICES)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()

    empresa = models.ForeignKey(
        Empresa,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='dias_no_laborables'
    )

    alcance = models.CharField(
        max_length=20,
        choices=Alcance.choices,
        default=Alcance.GLOBAL,
        help_text='Define si aplica a toda la empresa o solo a trabajadores seleccionados.',
    )

    trabajadores = models.ManyToManyField(
        Trabajador,
        blank=True,
        related_name='dias_no_laborables',
        verbose_name='Trabajadores afectados',
    )

    referencia = models.CharField(
        max_length=150,
        blank=True,
        null=True,
        help_text='Ejemplo: Memorándum RH-004-2026'
    )

    observaciones = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Día no laborable'
        verbose_name_plural = 'Días no laborables'
        ordering = ['-fecha_inicio', 'nombre']
        indexes = [
            models.Index(fields=['fecha_inicio', 'fecha_fin']),
            models.Index(fields=['tipo']),
            models.Index(fields=['activo']),
        ]

    def __str__(self):
        if self.fecha_inicio == self.fecha_fin:
            periodo = self.fecha_inicio.strftime('%d/%m/%Y')
        else:
            periodo = f'{self.fecha_inicio.strftime("%d/%m/%Y")} - {self.fecha_fin.strftime("%d/%m/%Y")}'

        empresa = self.empresa.nombre_comercial if self.empresa else 'Todas'
        return f'{self.nombre} ({periodo}) - {empresa}'

    @property
    def periodo_texto(self):
        if self.fecha_inicio == self.fecha_fin:
            return self.fecha_inicio.strftime('%d/%m/%Y')

        return f'{self.fecha_inicio.strftime("%d/%m/%Y")} - {self.fecha_fin.strftime("%d/%m/%Y")}'
