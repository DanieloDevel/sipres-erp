import re
from django import template


register = template.Library()


@register.filter
def ordenar_horas_biometrico(valor):
    """
    Ordena las horas del biométrico.

    Ejemplo:
    18:02:15,17:59:35,08:56:49
    ->
    08:56:49, 17:59:35, 18:02:15
    """
    if not valor:
        return ''

    texto = str(valor)

    horas = re.findall(r'\b\d{1,2}:\d{2}(?::\d{2})?\b', texto)

    if not horas:
        return texto

    def normalizar_hora(hora):
        partes = hora.split(':')

        if len(partes) == 2:
            horas_, minutos = partes
            segundos = '00'
        else:
            horas_, minutos, segundos = partes

        return int(horas_), int(minutos), int(segundos)

    horas_ordenadas = sorted(horas, key=normalizar_hora)

    return ', '.join(horas_ordenadas)