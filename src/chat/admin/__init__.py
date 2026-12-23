from django.contrib import admin

from chat.forms import RateLimitedAdminAuthenticationForm

from .message_admin import ChatMessageAdmin
from .room_admin import ChatRoomAdmin

admin.site.login_form = RateLimitedAdminAuthenticationForm

__all__ = ["ChatRoomAdmin", "ChatMessageAdmin"]
