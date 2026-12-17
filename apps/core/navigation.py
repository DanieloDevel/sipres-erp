from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import re


SENSITIVE_QUERY_KEYS = {
    "csrfmiddlewaretoken", "csrf", "token", "access_token", "refresh_token",
    "password", "passwd", "secret", "signature", "api_key", "apikey", "key", "next",
}


# `origen` es un identificador interno (p. ej. proyectos_aprobadas).
# No conservar URLs externas ni valores arbitrarios en WorkTabs.
INTERNAL_ORIGIN_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z", re.ASCII)


def safe_navigation_url(value):
    """Return a local, non-sensitive URL suitable for workspace navigation."""
    if not value:
        return ""
    raw = str(value)
    # urlsplit normaliza ciertas entradas que el navegador interpreta distinto.
    if not raw.startswith("/") or raw.startswith("//") or "\\" in raw or any(ord(c) < 32 or ord(c) == 127 for c in raw):
        return ""
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return ""
    if (parsed.scheme or parsed.netloc or "\\" in parsed.path
            or not parsed.path.startswith("/") or parsed.path.startswith("//")):
        return ""
    safe_query_items = []
    for key, val in parse_qsl(parsed.query, keep_blank_values=True):
        key_lower = key.lower()
        if key_lower in SENSITIVE_QUERY_KEYS:
            continue
        # `origen` solo admite tokens de navegación internos. Evita que una
        # URL aportada por el cliente acabe en `canonicalUrl` / WorkTabs.
        if key_lower == "origen" and not INTERNAL_ORIGIN_PATTERN.fullmatch(val):
            continue
        safe_query_items.append((key, val))
    query = urlencode(safe_query_items, doseq=True)
    return urlunsplit(("", "", parsed.path, query, parsed.fragment))


def embedded_navigation_url(value):
    """Keep ancestor navigation inside the active WorkTab iframe."""
    safe_url = safe_navigation_url(value)
    if not safe_url:
        return ""
    parsed = urlsplit(safe_url)
    query_items = parse_qsl(parsed.query, keep_blank_values=True)
    if not any(key == "embed" for key, _value in query_items):
        query_items.append(("embed", "1"))
    return urlunsplit(("", "", parsed.path, urlencode(query_items, doseq=True), parsed.fragment))


def build_navigation_context(*, module, section, title, canonical_url, tab_id="",
                             module_label="", module_url="", section_label="", section_url="",
                             parent_label="", parent_url=""):
    """Build the public navigation contract consumed by navigation-context.js."""
    crumbs = []
    if module_label:
        crumbs.append({"label": str(module_label), "url": embedded_navigation_url(module_url)})
    if section_label:
        crumbs.append({"label": str(section_label), "url": embedded_navigation_url(section_url)})
    if parent_label:
        crumbs.append({"label": str(parent_label), "url": embedded_navigation_url(parent_url)})
    crumbs.append({"label": str(title), "current": True})
    return {
        "module": str(module),
        "section": str(section),
        "title": str(title),
        "canonicalUrl": safe_navigation_url(canonical_url),
        "tabId": str(tab_id),
        "breadcrumbs": crumbs,
    }
