from rest_framework.permissions import SAFE_METHODS, BasePermission
from .models import PublishStatus


class IsAuthenticatedReadOrTeacherDraftOrAdminWrite(BasePermission):
    """
    GET: autenticado.
    POST/PATCH (conteúdo): teacher ou admin (rascunhos).
    Publicar/arquivar: só admin (validado nas views).
    """

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            return True
        role = getattr(user, "role", None)
        return role in ("teacher", "admin") or user.is_superuser

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        if user.is_superuser or user.role == "admin":
            return True
        return user.role == "teacher" and obj.created_by_id == user.pk and obj.publish_status == PublishStatus.DRAFT


# Compatibilidade com imports antigos
IsAuthenticatedReadOnlyOrStaffWrite = IsAuthenticatedReadOrTeacherDraftOrAdminWrite
