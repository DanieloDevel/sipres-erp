"""Clasificaciones sugeridas con captura libre para excepciones."""
from django import forms
from django.utils.html import format_html
from django.utils.safestring import mark_safe

OTRO = "__otro__"
TIPOS_ORGANISMO = (
    "Dependencia federal",
    "Dependencia estatal",
    "Gobierno municipal",
    "Empresa pública del Estado",
    "Organismo público descentralizado",
    "Universidad pública autónoma",
    "Organismo privado",
)
TIPOS_PROCEDIMIENTO = (
    "Licitación pública nacional",
    "Licitación pública internacional",
    "Invitación a cuando menos tres personas",
    "Adjudicación directa",
    "Licitación simplificada",
)


class SelectorTipo(forms.MultiWidget):
    def __init__(self, opciones):
        self.opciones = tuple(opciones)
        choices = [("", "Seleccione una opción")] + [(x, x) for x in opciones] + [(OTRO, "Otro")]
        super().__init__([forms.Select(choices=choices), forms.TextInput(attrs={"maxlength": 80, "placeholder": "Especifique el tipo"})])

    def decompress(self, value):
        if not value:
            return ["", ""]
        if value in self.opciones:
            return [value, ""]
        return [OTRO, value]

    def id_for_label(self, id_):
        return f"{id_}_0" if id_ else ""

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        select, custom = context["widget"]["subwidgets"]
        select["attrs"]["class"] = "form-select"
        custom["attrs"]["class"] = "form-control"
        custom["attrs"]["aria-label"] = "Especifique otro tipo"
        return context

    def render(self, name, value, attrs=None, renderer=None):
        # Renderizar únicamente plantillas nativas de Django. El renderer de
        # formularios no siempre incluye el directorio global de templates.
        select, custom = self.get_context(name, value, attrs)["widget"]["subwidgets"]
        selector_html = self._render(select["template_name"], {"widget": select}, renderer)
        custom_html = self._render(custom["template_name"], {"widget": custom}, renderer)
        script = mark_safe("""<script>
(function () {
  const raiz = document.currentScript.previousElementSibling;
  const selector = raiz.querySelector('select');
  const contenedor = raiz.querySelector('[data-lic-otro-tipo]');
  const texto = contenedor.querySelector('input');
  function actualizar() {
    const otro = selector.value === '__otro__';
    contenedor.hidden = !otro;
    texto.disabled = !otro;
    texto.required = otro;
  }
  selector.addEventListener('change', actualizar);
  actualizar();
})();
</script>""")
        return format_html(
            '<div data-lic-selector-tipo>{}<div class="mt-2" data-lic-otro-tipo>{}</div></div>{}',
            selector_html, custom_html, script,
        )


class CampoTipo(forms.MultiValueField):
    def __init__(self, opciones, *, label):
        choices = [("", "Seleccione una opción")] + [(x, x) for x in opciones] + [(OTRO, "Otro")]
        super().__init__(
            fields=(forms.ChoiceField(choices=choices, required=False),
                    forms.CharField(max_length=80, required=False)),
            widget=SelectorTipo(opciones), label=label,
            required=False, require_all_fields=False,
        )

    def compress(self, data_list):
        if not data_list:
            return ""
        seleccion, otro = data_list
        if seleccion == OTRO:
            if not otro:
                raise forms.ValidationError("Especifique el tipo cuando seleccione Otro.")
            return otro
        return seleccion or ""
