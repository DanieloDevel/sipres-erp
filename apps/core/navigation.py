from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


SENSITIVE_QUERY_KEYS = {
    "csrfmiddlewaretoken", "csrf", "token", "access_token", "refresh_token",
    "password", "passwd", "secret", "signature", "api_key", "apikey", "key", "next",
}


def safe_navigation_url(value):
    """Return a local, non-sensitive URL suitable for workspace navigation."""
    if not value:
        return ""
    parsed = urlsplit(str(value))
    if (parsed.scheme or parsed.netloc or "\\" in parsed.path
            or not parsed.path.startswith("/") or parsed.path.startswith("//")):
        return ""
    query = urlencode(
        [(key, val) for key, val in parse_qsl(parsed.query, keep_blank_values=True)
         if key.lower() not in SENSITIVE_QUERY_KEYS],
        doseq=True,
    )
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
