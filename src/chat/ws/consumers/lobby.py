import json

from chat.services.realtime import FRIENDS_GROUP_NAME, LOBBY_GROUP_NAME
from chat.ws.consumers.base import UserWebsocketConsumer


class LobbyConsumer(UserWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if user is None or user.is_anonymous:
            await self.close(code=4401)
            return
        self.user_id = user.id
        await self.channel_layer.group_add(LOBBY_GROUP_NAME, self.channel_name)
        await self.channel_layer.group_add(FRIENDS_GROUP_NAME, self.channel_name)
        await self.join_user_group(self.user_id)
        await self.accept()

    async def disconnect(self, close_code):
        await self.leave_user_group()
        await self.channel_layer.group_discard(LOBBY_GROUP_NAME, self.channel_name)
        await self.channel_layer.group_discard(FRIENDS_GROUP_NAME, self.channel_name)

    async def lobby_room_created(self, event):
        await self.send(
            text_data=json.dumps(
                {
                    "type": "room_created",
                    "room_hash": event["room_hash"],
                    "room_display": event["room_display"],
                    "room_icon": event["room_icon"],
                    "room_color": event["room_color"],
                }
            )
        )

    async def lobby_room_activity(self, event):
        # Don't blink the user's own activity.
        if event.get("from_user_id") == self.user_id:
            return
        await self.send(
            text_data=json.dumps(
                {
                    "type": "room_activity",
                    "room_hash": event["room_hash"],
                }
            )
        )

    async def lobby_room_recompute(self, event):
        await self.send(
            text_data=json.dumps(
                {
                    "type": "room_recompute",
                    "room_hash": event["room_hash"],
                }
            )
        )

    async def friends_changed(self, event):
        await self.send(text_data=json.dumps({"type": "friends_changed"}))
