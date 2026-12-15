"""LIC-UX-LIC-30: series y evidencias de recepción; nunca modifica existencias."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import unicodedata
from django import forms
from django.core.exceptions import ValidationError
from apps.core.validadores_archivos import validar_archivo_privado
from ..models.logistica import SerieRecepcionLicitacion, FotoRecepcionLicitacion

class MultiFotoInput(forms.ClearableFileInput):
    allow_multiple_selected=True

class MultiFotoField(forms.FileField):
    widget=MultiFotoInput
    def clean(self,data,initial=None):
        if not data:return []
        archivos=data if isinstance(data,(tuple,list)) else [data]
        if len(archivos)>6 or sum(a.size for a in archivos)>90*1024*1024:
            raise ValidationError('Adjunta hasta 6 fotografías y 90 MB por operación.')
        result=[];seen=set()
        for a in archivos:
            a=super().clean(a,initial)
            validar_archivo_privado(a,permitir_pdf=False,requerido=True,max_bytes=15*1024*1024)
            h=sha256()
            for chunk in a.chunks():h.update(chunk)
            a.seek(0);digest=h.hexdigest()
            if digest in seen:raise ValidationError('Hay fotografías repetidas en la selección.')
            seen.add(digest);result.append((a,digest))
        return result


def normalizar_serie(s):
    return unicodedata.normalize('NFC',s.strip()).casefold()


def campos_equipos(form,filas):
    for r in filas:
        key=str(r['clave'])
        form.fields['serie_'+key]=forms.CharField(required=False,max_length=60000,label=f"Series de {r['numero']} · {r['descripcion']} (opcional)",help_text='Una por línea; puedes pegar la columna de Excel. Solo para equipos identificados por serie.',widget=forms.Textarea(attrs={'rows':2,'class':'form-control','placeholder':'Una serie por línea'}))
    form.fields['fotos']=MultiFotoField(required=False,label='Fotografías de la recepción (opcional)',help_text='JPG, PNG o WEBP; hasta 6 archivos por operación, 15 MB cada uno.',widget=MultiFotoInput(attrs={'class':'form-control','accept':'.jpg,.jpeg,.png,.webp','multiple':True}))


def preparar_series(form,cantidades,expediente,recepcion=None):
    # Se invoca dentro del bloqueo del expediente y de la logística.
    d=form.cleaned_data; resultado=[]
    existentes=set(SerieRecepcionLicitacion.objects.filter(recepcion__logistica__adquisicion__fallo__expediente=expediente).values_list('partida','normalizada'))
    cuenta=Counter(SerieRecepcionLicitacion.objects.filter(recepcion=recepcion).values_list('partida',flat=True)) if recepcion else Counter()
    for k,v in d.items():
        if not k.startswith('serie_') or not v:continue
        clave=k[6:];series=[x.strip() for x in v.splitlines() if x.strip()]
        if len(series)+cuenta[clave]>Decimal(cantidades.get(clave,'0')):
            form.add_error(k,'Las series no pueden superar las unidades recibidas de esta partida.');continue
        for s in series:
            norm=normalizar_serie(s)
            if len(s)>180 or len(norm)>180 or any(unicodedata.category(c).startswith('C') for c in s):
                form.add_error(k,'Número de serie no válido (máximo 180 caracteres, sin caracteres de control).');break
            if (clave,norm) in existentes:
                form.add_error(k,f'La serie {s} ya está registrada para esta partida.');break
            existentes.add((clave,norm));resultado.append((clave,s,norm))
    if recepcion and d.get('fotos'):
        if FotoRecepcionLicitacion.objects.filter(recepcion=recepcion,sha256__in=[h for _,h in d['fotos']]).exists():
            form.add_error('fotos','Alguna fotografía ya está registrada en esta recepción.')
    if form.errors:raise ValidationError('Revisa los números de serie y fotografías.')
    return resultado


def guardar_equipos(recepcion,series,fotos,actor,archivos_guardados):
    for clave,s,norm in series:
        SerieRecepcionLicitacion.objects.create(recepcion=recepcion,partida=clave,serie=s,normalizada=norm,registrado_por=actor)
    for a,digest in fotos:
        obj=FotoRecepcionLicitacion(recepcion=recepcion,nombre_original=Path(a.name).name[:255],sha256=digest,registrado_por=actor)
        obj.archivo.save(a.name,a,save=False)
        archivos_guardados.append((obj.archivo.storage,obj.archivo.name))
        obj.save()


def series_disponibles(expediente,clave):
    return SerieRecepcionLicitacion.objects.filter(recepcion__logistica__adquisicion__fallo__expediente=expediente,recepcion__entregado_en__isnull=False,partida=str(clave),entrega_contractual__isnull=True).select_related('recepcion')


def vincular_entrega(form,entrega,cantidades):
    # Opcional: no inferir series específicas a partir de cantidades.
    for k,registros in form.cleaned_data.items():
        if not k.startswith('equipos_'):continue
        clave=k[8:]; ids=[s.pk for s in registros]
        if len(ids)>Decimal(cantidades.get(clave,'0')):
            form.add_error(k,'Selecciona como máximo las unidades entregadas.');raise ValidationError('Revisa las series de la entrega.')
        if ids:
            n=series_disponibles(entrega.contrato.expediente,clave).filter(pk__in=ids).update(entrega_contractual=entrega)
            if n!=len(ids):raise ValidationError('Cambió la disponibilidad de las series. Recarga el expediente.')
