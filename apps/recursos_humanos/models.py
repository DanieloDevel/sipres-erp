#apps/recursos_humanos/models.py
from django.db import models
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.conf import settings
from apps.direccion.models import Empresa
from datetime import time 


class Area(models.Model):
    nombre = models.CharField(max_length=120, unique=True)
    descripcion = models.TextField(blank=True, null=True)
    activa = models.BooleanField(default=True)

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

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Puesto'
        verbose_name_plural = 'Puestos'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

class Trabajador(models.Model):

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
    
    

    curp = models.CharField(max_length=18, unique=True)
    rfc = models.CharField(max_length=13, unique=True)
    nss = models.CharField(
        max_length=15,
        verbose_name='Número de Seguridad Social',
        blank=True,
        null=True
    )

    telefono = models.CharField(max_length=20, blank=True, null=True)
    correo = models.EmailField(blank=True, null=True)
    domicilio = models.TextField(blank=True, null=True)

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
    salario_diario = models.DecimalField(max_digits=10, decimal_places=2)

    estado_laboral = models.CharField(
        max_length=30,
        choices=EstadoLaboral.choices,
        default=EstadoLaboral.REGISTRADO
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
    def tiene_infonavit_texto(self):
        return 'sí' if self.tiene_credito_infonavit else 'no'

    def clean(self):
        errores = {}

        if self.curp:
            self.curp = self.curp.upper().strip()
            if len(self.curp) != 18:
                errores['curp'] = 'La CURP debe tener 18 caracteres.'

        if self.rfc:
            self.rfc = self.rfc.upper().strip()
            if len(self.rfc) not in [12, 13]:
                errores['rfc'] = 'El RFC debe tener 12 o 13 caracteres.'

        if self.sexo == self.Sexo.MASCULINO:
            if self.estado_cartilla_militar == self.EstadoCartilla.NO_APLICA:
                errores['estado_cartilla_militar'] = (
                    'La cartilla militar debe indicarse para trabajadores masculinos.'
                )
        else:
            self.estado_cartilla_militar = self.EstadoCartilla.NO_APLICA
            self.numero_cartilla_militar = None

        if self.tiene_credito_infonavit and not self.numero_credito_infonavit:
            errores['numero_credito_infonavit'] = (
                'Debe capturar el número de crédito INFONAVIT.'
            )

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

class PlantillaDocumento(models.Model):

    class TipoDocumento(models.TextChoices):
        CONTRATO_PRUEBA_30_DIAS = 'CONTRATO_PRUEBA_30_DIAS', 'Contrato prueba 30 días'
        CONTRATO_1_ANIO = 'CONTRATO_1_ANIO', 'Contrato 1 año'
        RESGUARDO = 'RESGUARDO', 'Resguardo'
        FINIQUITO = 'FINIQUITO', 'Finiquito'
        CARTA_VACACIONES = 'CARTA_VACACIONES', 'Carta de vacaciones'
        CONSTANCIA_LABORAL = 'CONSTANCIA_LABORAL', 'Constancia laboral'
        ACTA_ADMINISTRATIVA = 'ACTA_ADMINISTRATIVA', 'Acta administrativa'
        MEMORANDUM = 'MEMORANDUM', 'Memorándum'
        CARTA_RECOMENDACION = 'CARTA_RECOMENDACION', 'Carta de recomendación'
        RENUNCIA_VOLUNTARIA = 'RENUNCIA_VOLUNTARIA', 'Renuncia voluntaria'
        OTRO = 'OTRO', 'Otro'

    nombre = models.CharField(max_length=160)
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
        return f'{self.nombre} - {self.get_tipo_documento_display()}'

    def clean(self):
        errores = {}

        if self.archivo:
            nombre_archivo = self.archivo.name.lower()
            if not nombre_archivo.endswith('.docx'):
                errores['archivo'] = 'Solo se permiten plantillas en formato .docx.'

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)   

class ContratoTrabajador(models.Model):

    class TipoContrato(models.TextChoices):
        PRUEBA_30_DIAS = 'PRUEBA_30_DIAS', 'Prueba 30 días'
        CONTRATO_1_ANIO = 'CONTRATO_1_ANIO', 'Contrato 1 año'

    class EstadoContrato(models.TextChoices):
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
        related_name='contratos_generados'
    )

    tipo_contrato = models.CharField(
        max_length=30,
        choices=TipoContrato.choices
    )
    numero_prueba = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        verbose_name='Número de contrato de prueba',
        help_text='Aplica solo para contratos de prueba: 1, 2 o 3.'
    )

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

    archivo_generado = models.FileField(
        upload_to='recursos_humanos/contratos/generados/',
        blank=True,
        null=True
    )

    archivo_firmado = models.FileField(
        upload_to='recursos_humanos/contratos/firmados/',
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

    fecha_firma = models.DateField(blank=True, null=True)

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
    fecha_firma = models.DateField(blank=True, null=True)

    observaciones = models.TextField(blank=True, null=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    @property
    def tipo_contrato_flujo_display(self):
        if self.tipo_contrato == self.TipoContrato.PRUEBA_30_DIAS:
            if self.numero_prueba:
                return f'Prueba 30 días {self.numero_prueba}/3'
            return 'Prueba 30 días'

        if self.tipo_contrato == self.TipoContrato.CONTRATO_1_ANIO:
            return 'Contrato anual'

        return self.get_tipo_contrato_display()


    @property
    def vigencia_texto(self):
        if self.fecha_inicio and self.fecha_fin:
            return f'{self.fecha_inicio.strftime("%d/%m/%Y")} al {self.fecha_fin.strftime("%d/%m/%Y")}'

        return 'Sin vigencia'

    class Meta:
        verbose_name = 'Contrato de trabajador'
        verbose_name_plural = 'Contratos de trabajadores'
        ordering = ['-fecha_generacion']

    def __str__(self):
        return f'{self.get_tipo_contrato_display()} - {self.trabajador.nombre_completo}'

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

    tipo_destinatario = models.CharField(
        max_length=30,
        choices=DestinatarioTipo.choices,
        default=DestinatarioTipo.TODO_PERSONAL,
        verbose_name='Dirigido a'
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

        return 'A TODO EL PERSONAL DE LA EMPRESA'

    def save(self, *args, **kwargs):
        empresa_base = self.empresa

        if not empresa_base and self.trabajador_id and self.trabajador and self.trabajador.empresa:
            empresa_base = self.trabajador.empresa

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

class ResguardoTrabajador(models.Model):

    class EstadoResguardo(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        GENERADO = 'GENERADO', 'Generado'
        ACTIVO = 'ACTIVO', 'Activo'
        DEVUELTO = 'DEVUELTO', 'Devuelto'
        DANADO = 'DANADO', 'Dañado'
        EXTRAVIADO = 'EXTRAVIADO', 'Extraviado'
        CANCELADO = 'CANCELADO', 'Cancelado'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        related_name='resguardos'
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

    def __str__(self):
        return f'Resguardo #{self.id} - {self.trabajador.nombre_completo}'


class DetalleResguardoTrabajador(models.Model):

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

    resguardo = models.ForeignKey(
        ResguardoTrabajador,
        on_delete=models.CASCADE,
        related_name='detalles'
    )

    tipo_articulo = models.CharField(
        max_length=40,
        choices=TipoArticulo.choices
    )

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

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
        
        
class BajaTrabajador(models.Model):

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

        if self.fecha_baja:
            hoy = timezone.now().date()

            if self.fecha_baja > hoy:
                errores['fecha_baja'] = 'La fecha de baja no puede ser futura.'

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

    def calcular_dias(self):
        if self.fecha_inicio and self.fecha_fin:
            return (self.fecha_fin - self.fecha_inicio).days + 1
        return 1

    def save(self, *args, **kwargs):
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


class AsistenciaDiaria(models.Model):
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
    
class DiaNoLaborable(models.Model):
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