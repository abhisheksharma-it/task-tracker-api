from rest_framework.permissions import BasePermission


class IsTaskOwner(BasePermission):
    """Ensure users can only inspect, modify, or trigger their own tasks."""

    def has_object_permission(self, request, view, obj) -> bool:
        return obj.owner_id == request.user.id