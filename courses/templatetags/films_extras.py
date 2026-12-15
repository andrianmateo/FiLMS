import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def summary_html(text):
    """Render the simple summary format (## headings, '- ' bullets, paragraphs) as safe HTML."""
    out, in_list = [], False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            if in_list:
                out.append("</ul>")
                in_list = False
            continue
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            item = escape(line[2:].strip())
            item = re.sub(r"^([^:]{2,60}):", r"<strong>\1:</strong>", item, count=1)
            out.append(f"<li>{item}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("## "):
            out.append(f"<h3>{escape(line[3:].strip())}</h3>")
        elif line.startswith("#"):
            out.append(f"<h3>{escape(line.lstrip('#').strip())}</h3>")
        else:
            out.append(f"<p>{escape(line)}</p>")
    if in_list:
        out.append("</ul>")
    return mark_safe("\n".join(out))


@register.filter
def letter(index):
    try:
        return "ABCD"[int(index)]
    except (ValueError, IndexError, TypeError):
        return ""


@register.filter
def percent(value, total):
    try:
        return round(100 * float(value) / float(total))
    except (ValueError, ZeroDivisionError, TypeError):
        return 0
