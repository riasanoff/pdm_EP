from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def role_required(*allowed_roles):
    """Пропускает только пользователей с одной из указанных ролей.

    Пример:
        @role_required('admin', 'engineer')
        def my_view(request): ...
    """
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def _wrapped(request, *args, **kwargs):
            profile = getattr(request.user, 'profile', None)
            if profile is None or profile.role not in allowed_roles:
                raise PermissionDenied('Недостаточно прав')
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator