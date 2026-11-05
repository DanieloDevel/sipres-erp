from django import template
from django.utils.html import json_script

from apps.core.navigation import build_navigation_context


register = template.Library()


@register.simple_tag(takes_context=True)
def sipres_navigation_context(context, module, section, title, module_label="", module_url="",
                              section_label="", section_url="", tab_id="", parent_label="", parent_url=""):
    request = context.get("request")
    canonical_url = request.get_full_path() if request else ""
    data = build_navigation_context(
        module=module,
        section=section,
        title=title,
        canonical_url=canonical_url,
        tab_id=tab_id,
        module_label=module_label,
        module_url=module_url,
        section_label=section_label,
        section_url=section_url,
        parent_label=parent_label,
        parent_url=parent_url,
    )
    return json_script(data, "sipresNavigationContext")
