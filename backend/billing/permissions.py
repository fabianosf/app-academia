from rest_framework.permissions import BasePermission
from .services import entitlement


class HasCommercialAccess(BasePermission):
    message = "Assinatura necessária para acessar este recurso."

    def has_permission(self, request, view):
        return request.user.is_authenticated and entitlement(request.user)
