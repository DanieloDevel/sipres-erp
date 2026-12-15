from decimal import Decimal, InvalidOperation
from django import template
register=template.Library()

@register.filter
def lic_dinero(value):
    if value is None or value=='': return '—'
    try:
        n=Decimal(str(value))
        if not n.is_finite(): return '—'
        return ('-$' if n<0 else '$')+format(abs(n),',.2f')
    except (InvalidOperation,ValueError,TypeError): return str(value)

@register.filter
def lic_precio(value):
    if value is None or value=='': return '—'
    try:
        n=Decimal(str(value))
        if not n.is_finite(): return '—'
        s=format(abs(n),',.4f').rstrip('0')
        if s.endswith('.'): s+='00'
        elif len(s.rsplit('.',1)[-1])==1:s+='0'
        return ('-$' if n<0 else '$')+s
    except (InvalidOperation,ValueError,TypeError): return str(value)

@register.filter
def lic_cantidad(value):
    if value is None or value=='': return '—'
    try:
        n=Decimal(str(value))
        if not n.is_finite(): return '—'
        s=format(n,',f')
        return s.rstrip('0').rstrip('.') if '.' in s else s
    except (InvalidOperation,ValueError,TypeError): return str(value)
