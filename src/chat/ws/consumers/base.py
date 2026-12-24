from channels.generic.websocket import AsyncWebsocketConsumer

from chat.services.realtime import user_group_name


class UserWebsocketConsumer(AsyncWebsocketConsumer):
    """Base for sockets that belong to a signed-in user and end with the account."""

    closing = False

    async def join_user_group(self, user_id):
        self._user_group = user_group_name(user_id)
        await self.channel_layer.group_add(self._user_group, self.channel_name)

    async def leave_user_group(self):
        if hasattr(self, "_user_group"):
            await self.channel_layer.group_discard(self._user_group, self.channel_name)

    async def send(self, *args, **kwargs):
        # Events queued before the disconnect must not reach the client after it.
        if not self.closing:
            await super().send(*args, **kwargs)

    async def force_disconnect(self, event):
        # Leave all groups right away instead of waiting for the client to hang up.
        self.closing = True
        await self.disconnect(4401)
        await self.close(code=4401)
