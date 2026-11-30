from rest_framework.permissions import BasePermission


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
