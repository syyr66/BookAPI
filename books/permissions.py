from rest_framework import permissions


class IsBookAuthorOrAdmin(permissions.BasePermission):
    """
        Controls access to books.

        - Anyone can view books. 
        - Authors and staff can create books.
        - Authors can update and delete only their own books.
        - Staff can update and delete any book.
    """
    
    def has_permission(self, request, view):
        # Can user perform this kind of operation?
        if request.method in permissions.SAFE_METHODS:
            return True
        user = request.user
        return user.is_authenticated and (user.is_staff or user.is_author)
    
    def has_object_permission(self, request, view, obj):
        # Can user perform an operation on this object?
        if request.method in permissions.SAFE_METHODS:
            return True
        user = request.user
        return user.is_staff or (obj.author_id is not None and obj.author_id == user.author_profile_id)
