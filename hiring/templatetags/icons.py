from django import template
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icon(name, size=20):
    return format_html(
        '<svg aria-hidden="true" class="icon" width="{}" height="{}" viewBox="0 0 24 24"><use href="/static/lucide.svg#{}"></use></svg>',
        size,
        size,
        name,
    )
