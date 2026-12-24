"""Regression tests for the security review (each one failed before its fix)."""

import io
from datetime import timedelta
from unittest.mock import patch

from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import User
from django.core.cache import caches
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from chat.models import ChatImage, ChatMessage, ChatRoom, DirectMessage, Friendship
from chat.services.avatar import process_avatar
from chat.services.rate_limit import is_rate_limited
from djchat.asgi import application

PASSWORD = "Str0ng-Pass-77"
LOGIN = "/accounts/login/"


def make_user(name, **kwargs):
    return User.objects.create_user(username=name, password=PASSWORD, **kwargs)


def make_room(name="vault", password="room-secret"):
    room = ChatRoom(name=name)
    room.set_password(password)
    room.save()
    return room


def enter(client, room, password="room-secret"):
    return client.post(
        reverse("enter-room"), {"room_name": room.name, "room_password": password}
    )


def signed_in(user):
    client = Client()
    client.force_login(user)
    return client


class LimitedTestCase(TestCase):
    def setUp(self):
        caches["ratelimit"].clear()


class TestLoginLimit(LimitedTestCase):
    def _fail(self, url, name, times=10):
        for _ in range(times):
            self.client.post(url, {"username": name, "password": "wrong"})

    def _logs_in(self, url, name):
        self.client.post(url, {"username": name, "password": PASSWORD})
        return "_auth_user_id" in self.client.session

    def test_unicode_variant_shares_the_counter(self):
        make_user("alice")
        self._fail(LOGIN, "alice")
        self.assertFalse(self._logs_in(LOGIN, "alice"))
        self.assertFalse(self._logs_in(LOGIN, "\uff41lice"))

    def test_admin_login_is_limited_together_with_the_site(self):
        User.objects.create_superuser("boss", password=PASSWORD)
        admin_login = reverse("admin:login")
        self._fail(LOGIN, "boss", 5)
        self._fail(admin_login, "boss", 5)
        self.assertFalse(self._logs_in(admin_login, "boss"))
        self.assertFalse(self._logs_in(LOGIN, "boss"))

    def test_login_below_the_limit_works_and_message_is_shown_above_it(self):
        make_user("alice")
        self._fail(LOGIN, "alice", 9)
        self.assertTrue(self._logs_in(LOGIN, "alice"))
        self.client.logout()
        response = self.client.post(LOGIN, {"username": "alice", "password": "x"})
        self.assertContains(response, "Too many login attempts")

    def test_flooding_does_not_evict_a_counter(self):
        for _ in range(10):
            is_rate_limited("rl:login:victim", 10, 300)
        for i in range(1000):
            is_rate_limited(f"rl:login:filler{i}", 10, 300)
        self.assertTrue(is_rate_limited("rl:login:victim", 10, 300))


class TestRooms(LimitedTestCase):
    def test_new_session_does_not_reset_password_guesses(self):
        eve, room = make_user("eve"), make_room()
        for _ in range(2):
            client = signed_in(eve)
            for _ in range(5):
                enter(client, room, "wrong")
        client = signed_in(eve)
        enter(client, room)
        response = client.get(reverse("room", args=[room.public_id]))
        self.assertRedirects(response, reverse("index"))

    def test_other_members_are_not_locked_out(self):
        room, eve, bob = make_room(), make_user("eve"), make_user("bob")
        client = signed_in(eve)
        for _ in range(11):
            enter(client, room, "wrong")
        client = signed_in(bob)
        enter(client, room)
        self.assertEqual(
            client.get(reverse("room", args=[room.public_id])).status_code, 200
        )

    def test_recreated_room_needs_its_password(self):
        room = make_room()
        client = signed_in(make_user("eve"))
        enter(client, room)
        room.delete()
        again = make_room(password="another-secret")
        response = client.get(reverse("room", args=[again.public_id]))
        self.assertRedirects(response, reverse("index"))

    def test_short_password_is_refused_for_new_rooms(self):
        client = signed_in(make_user("eve"))
        client.post(
            reverse("enter-room"), {"room_name": "tiny", "room_password": "1234567"}
        )
        self.assertFalse(ChatRoom.objects.filter(name="tiny").exists())


class TestFriendship(TestCase):
    def test_ban_and_unban_do_not_create_a_friendship(self):
        eve, bob = make_user("eve"), make_user("bob")
        client = signed_in(eve)
        client.post(reverse("api-friends-ban"), {"username": "bob"})
        response = client.post(reverse("api-friends-unban"), {"username": "bob"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Friendship.exists_between(eve.id, bob.id))


class TestImages(TestCase):
    def _upload(self, data):
        room = make_room()
        client = signed_in(make_user("eve"))
        enter(client, room)
        return client.post(
            reverse("upload-image", args=[room.public_id]),
            {"image": SimpleUploadedFile("a.jpg", data)},
        )

    def _jpeg(self):
        exif = Image.Exif()
        exif[0x010F] = "SECRETCAMERA"
        buf = io.BytesIO()
        Image.effect_noise((400, 400), 90).convert("RGB").save(buf, "JPEG", exif=exif)
        return buf.getvalue()

    def test_image_that_cannot_be_reencoded_is_refused(self):
        data = self._jpeg()
        response = self._upload(data[: len(data) // 2])
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ChatImage.objects.exists())

    def test_metadata_is_dropped(self):
        with patch("chat.models.image.ChatImage.save"):
            with patch("django.db.models.fields.files.FieldFile.save") as save:
                save.side_effect = StopIteration
                with self.assertRaises(StopIteration):
                    self._upload(self._jpeg())
        self.assertNotIn(b"SECRETCAMERA", save.call_args.args[1].getvalue())

    @override_settings(CHAT_IMAGE_MAX_PIXELS=100_000)
    def test_too_many_pixels_are_refused(self):
        self.assertEqual(self._upload(self._jpeg()).status_code, 400)

    @override_settings(AVATAR_MAX_FRAMES=3)
    def test_avatar_with_too_many_frames_is_refused(self):
        frames = [Image.new("RGB", (8, 8), (i * 40, 0, 0)) for i in range(5)]
        buf = io.BytesIO()
        frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:])
        buf.seek(0)
        with self.assertRaises(ValueError):
            process_avatar(buf, allow_animation=True)


class TestCleanup(TestCase):
    def test_everything_expired_is_deleted(self):
        a, b, room = make_user("a"), make_user("b"), make_room()
        now = timezone.now()
        for expires in (now - timedelta(minutes=1), now + timedelta(hours=1)):
            DirectMessage.objects.create(
                from_user=a, to_user=b, message="dm", expires_at=expires
            )
            ChatMessage.objects.create(room=room, message="m", expires_at=expires)
        call_command("cleanup_expired", stdout=io.StringIO())
        self.assertEqual(DirectMessage.objects.count(), 1)
        self.assertEqual(ChatMessage.objects.count(), 1)


class TestContentPolicy(TestCase):
    def test_pages_send_the_policy_and_have_no_inline_scripts(self):
        client = signed_in(User.objects.create_superuser("boss", password=PASSWORD))
        make_room()
        for name in ("index", "admin-user-approval-list", "admin-room-control-list"):
            response = client.get(reverse(name))
            policy = response.headers["Content-Security-Policy"]
            self.assertIn("script-src 'self';", policy + ";")
            html = response.content.decode()
            self.assertNotIn("<script>", html)
            self.assertNotIn("onclick=", html)


class TestSockets(TransactionTestCase):
    def setUp(self):
        caches["ratelimit"].clear()

    def _socket(self, path, client, origin=b"http://localhost"):
        cookie = "sessionid=" + client.cookies["sessionid"].value
        return WebsocketCommunicator(
            application,
            path,
            headers=[(b"cookie", cookie.encode()), (b"origin", origin)],
        )

    def _member(self, name, room):
        user = make_user(name)
        client = signed_in(user)
        enter(client, room)
        return user, client

    def test_disabled_and_deleted_users_are_disconnected_everywhere(self):
        room = make_room()
        _, alice_client = self._member("alice", room)

        def disable(user):
            user.is_active = False
            user.save()

        for name, act in (("eve", disable), ("mallory", lambda u: u.delete())):
            user, client = self._member(name, room)

            async def scenario():
                alice = self._socket(f"/ws/chat/{room.public_id}/", alice_client)
                chat = self._socket(f"/ws/chat/{room.public_id}/", client)
                lobby = self._socket("/ws/lobby/", client)
                for socket in (alice, chat, lobby):
                    self.assertTrue((await socket.connect())[0])
                await sync_to_async(act)(user)
                for socket in (chat, lobby):
                    event = await socket.receive_output(3)
                    while event["type"] != "websocket.close":
                        event = await socket.receive_output(3)
                    self.assertEqual(event["code"], 4401)
                await chat.send_json_to({"message": "still here"})
                await alice.send_json_to({"message": "after the ban"})
                self.assertTrue(await chat.receive_nothing(0.3))
                again = self._socket(f"/ws/chat/{room.public_id}/", client)
                self.assertFalse((await again.connect())[0])
                await alice.disconnect()

            async_to_sync(scenario)()
        self.assertFalse(ChatMessage.objects.filter(message="still here").exists())

    def test_foreign_origin_is_rejected(self):
        room = make_room()
        _, client = self._member("alice", room)

        async def scenario():
            path = f"/ws/chat/{room.public_id}/"
            foreign = self._socket(path, client, b"http://evil.example")
            self.assertFalse((await foreign.connect())[0])

        async_to_sync(scenario)()

    def test_same_first_40_characters_do_not_share_messages(self):
        room = make_room()
        owner, _ = self._member("a" * 40 + "1", room)
        _, client = self._member("a" * 40 + "2", room)
        message = ChatMessage.objects.create(
            room=room, user=owner, username=owner.username[:40], message="original"
        )

        async def scenario():
            socket = self._socket(f"/ws/chat/{room.public_id}/", client)
            await socket.connect()
            for kind in ("message.edit", "message.delete"):
                await socket.send_json_to(
                    {"type": kind, "message_id": message.id, "message": "changed"}
                )
            await socket.send_json_to({"message": "probe"})
            self.assertEqual((await socket.receive_json_from(3))["message"], "probe")
            await socket.disconnect()

        async_to_sync(scenario)()
        message.refresh_from_db()
        self.assertEqual((message.message, message.is_deleted), ("original", False))
