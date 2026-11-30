from django import template

register = template.Library()


@register.filter
def has_role(user, roles_csv):
    """Проверяет, имеет ли пользователь одну из указанных ролей.

    Использование в шаблоне:
        {% if user|has_role:"admin,engineer" %} ... {% endif %}
    """
    if not user or not user.is_authenticated:
        return False
    profile = getattr(user, 'profile', None)
    if profile is None:
        return False
    allowed = [r.strip() for r in roles_csv.split(',')]
    return profile.role in allowed


@register.filter
def role_display(user):
    """Возвращает читаемое название роли пользователя."""
    profile = getattr(user, 'profile', None)
    return profile.get_role_display() if profile else '—'