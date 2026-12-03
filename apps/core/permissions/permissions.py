from rest_framework.permissions import BasePermission

# NOTE: despite the historical "OrReadOnly" names, both classes deny every
# method (reads included) to anyone who is not an authenticated administrator.
# They are the API-wide default (REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]);
# public endpoints must opt out explicitly with AllowAny.


class IsSuperOrReadOnly(BasePermission):
    """Allows access only to authenticated staff users."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_staff)


class IsAdminOrReadOnly(BasePermission):
    """Allows access only to authenticated users with the administrator role."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and getattr(user, "rol", None) == "administrator"
        )
