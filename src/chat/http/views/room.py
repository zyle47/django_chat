import io
import mimetypes
import os

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from PIL import Image

from chat.models import ChatImage, ChatRoom, UserRoomRead
from chat.models.profile import UserProfile
from chat.services.avatar import ALLOWED_FORMATS
from chat.services.realtime import publish_room_activity
from chat.services.room_access import grant_room_access, has_room_access
from chat.services.room_colors import room_color_for_username
from chat.services.room_display import room_display as _room_display
from chat.services.tiers import active_image_cap, effective_level

User = get_user_model()


def _batch_resolve_tiers(user_ids):
    """Return a {user_id: level} mapping for the given user_ids.

    Superusers resolve to "platinum". Users with no profile resolve to "bronze".
    Performs at most two queries: one for superuser flags, one for profiles.
    """
    if not user_ids:
        return {}

    user_ids = list(set(user_ids))

    # One query: find which of these user_ids are superusers.
    superuser_ids = set(
        User.objects.filter(id__in=user_ids, is_superuser=True).values_list(
            "id", flat=True
        )
    )

    # One query: fetch profiles for the non-superuser ids.
    non_super_ids = [uid for uid in user_ids if uid not in superuser_ids]
    profile_levels = {}
    if non_super_ids:
        for uid, level in UserProfile.objects.filter(
            user_id__in=non_super_ids
        ).values_list("user_id", "level"):
            profile_levels[uid] = level

    result = {}
    for uid in user_ids:
        if uid in superuser_ids:
            result[uid] = "platinum"
        else:
            result[uid] = profile_levels.get(uid) or "bronze"
    return result


def _is_valid_image(f):
    header = f.read(12)
    f.seek(0)
    if header[:3] == b"\xff\xd8\xff":
        return "jpg"
    if header[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if header[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "webp"
    return None


@login_required
def room(request, public_id):
    room_obj = ChatRoom.objects.filter(public_id=public_id, is_deleted=False).first()
    if room_obj is None:
        messages.error(request, "Room does not exist or is unavailable.")
        return redirect("index")

    if request.user.is_superuser:
        grant_room_access(request.session, room_obj)
    elif not has_room_access(request.session, room_obj):
        messages.error(
            request, "Enter room password from the lobby to access this room."
        )
        return redirect("index")

    now = timezone.now()

    UserRoomRead.objects.update_or_create(
        user=request.user,
        room=room_obj,
        defaults={"last_read_at": now},
    )

    recent_messages = list(
        room_obj.messages.filter(is_deleted=False)
        .exclude(expires_at__lte=now)
        .order_by("created_at")
    )
    recent_images = list(
        ChatImage.objects.filter(room=room_obj, expires_at__gt=now).order_by(
            "uploaded_at"
        )
    )

    # Collect all author user_ids for a single batch tier lookup.
    author_ids = []
    for entry in recent_messages:
        if entry.user_id is not None:
            author_ids.append(entry.user_id)
    for img in recent_images:
        if img.user_id is not None:
            author_ids.append(img.user_id)
    tier_by_user = _batch_resolve_tiers(author_ids)

    items = []
    for entry in recent_messages:
        items.append(
            {
                "type": "message",
                "id": entry.id,
                "username": entry.username,
                "message": entry.message,
                "edited_at": entry.edited_at,
                "time": entry.created_at,
                "expires_at": entry.expires_at,
                "color": room_color_for_username(room_obj.name, entry.username),
                "is_mine": entry.user_id == request.user.id,
                "tier": tier_by_user.get(entry.user_id, "bronze"),
            }
        )
    for img in recent_images:
        items.append(
            {
                "type": "image",
                "id": img.id,
                "username": img.username,
                "color": img.color,
                "caption": img.caption,
                "time": img.uploaded_at,
                "expires_at": img.expires_at,
                "is_mine": img.user_id == request.user.id,
                "tier": tier_by_user.get(img.user_id, "bronze"),
            }
        )
    items.sort(key=lambda x: x["time"])

    disp = _room_display(
        room_obj.name,
        custom_color=room_obj.custom_color,
        custom_icon=room_obj.custom_icon,
    )
    context = {
        "room_name": room_obj.name,
        "public_id": room_obj.public_id,
        "items": items,
        "username": request.user.username,
        "room_icon": disp["icon"],
        "room_color": disp["color"],
    }
    return render(request, "chat/room.html", context)


@login_required
@require_POST
def upload_image(request, public_id):
    room_obj = ChatRoom.objects.filter(public_id=public_id, is_deleted=False).first()
    if room_obj is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if not has_room_access(request.session, room_obj):
        return JsonResponse({"error": "No access."}, status=403)

    f = request.FILES.get("image")
    if not f:
        return JsonResponse({"error": "No file provided."}, status=400)
    if f.size > settings.CHAT_IMAGE_MAX_BYTES:
        return JsonResponse({"error": "File too large (max 5 MB)."}, status=400)

    ext = _is_valid_image(f)
    if not ext:
        return JsonResponse(
            {"error": "Not a supported image (JPEG/PNG/GIF/WebP)."}, status=400
        )

    active_count = ChatImage.objects.filter(
        room=room_obj, user=request.user, expires_at__gt=timezone.now()
    ).count()
    cap = active_image_cap(request.user)
    if active_count >= cap:
        return JsonResponse(
            {"error": f"Max {cap} images per user."},
            status=400,
        )

    caption = request.POST.get("caption", "").strip()[:1000]
    color = room_color_for_username(room_obj.name, request.user.username)
    expires_at = timezone.now() + timezone.timedelta(
        seconds=settings.CHAT_IMAGE_EXPIRY_SECONDS
    )

    # Re-encode to WebP via Pillow (decompression bomb guard applied first). This
    # also drops EXIF (GPS, camera), so a file that can't be re-encoded is refused
    # rather than stored as uploaded.
    try:
        _prev_max = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = settings.CHAT_IMAGE_MAX_PIXELS
        pil_img = Image.open(f, formats=ALLOWED_FORMATS)
        # Pillow itself only warns up to twice the limit.
        if pil_img.width * pil_img.height > settings.CHAT_IMAGE_MAX_PIXELS:
            raise ValueError("too many pixels")
        pil_img.verify()  # raises on corrupt files
        f.seek(0)
        pil_img = Image.open(f, formats=ALLOWED_FORMATS)
        pil_img = (
            pil_img.convert("RGBA")
            if pil_img.mode in ("RGBA", "LA", "P")
            else pil_img.convert("RGB")
        )
        buf = io.BytesIO()
        pil_img.save(buf, format="WEBP", quality=82, method=4)
        buf.seek(0)
        compressed = buf
    except Exception:
        return JsonResponse({"error": "Could not process image."}, status=400)
    finally:
        Image.MAX_IMAGE_PIXELS = _prev_max

    img = ChatImage(
        room=room_obj,
        user=request.user,
        username=request.user.username[:40],
        color=color,
        caption=caption,
        expires_at=expires_at,
    )
    img.image.save(f"{request.user.username}.webp", compressed, save=True)

    channel_layer = get_channel_layer()
    async_to_sync(channel_layer.group_send)(
        f"chat_{room_obj.public_id}",
        {
            "type": "chat_image",
            "image_id": img.id,
            "image_url": f"/chat/image/{img.id}/",
            "username": img.username,
            "color": color,
            "caption": img.caption,
            "expires_at": img.expires_at.isoformat(),
            "tier": effective_level(request.user),
        },
    )
    publish_room_activity(room_obj.name, request.user.id)
    return JsonResponse(
        {
            "ok": True,
            "image_id": img.id,
            "expires_at": img.expires_at.isoformat(),
        }
    )


@login_required
def serve_image(request, image_id):
    img = get_object_or_404(ChatImage, id=image_id)
    if not has_room_access(request.session, img.room):
        raise Http404
    if timezone.now() > img.expires_at:
        raise Http404
    if not img.image or not os.path.isfile(img.image.path):
        raise Http404
    content_type, _ = mimetypes.guess_type(img.image.name)
    response = FileResponse(
        open(img.image.path, "rb"),
        content_type=content_type or "application/octet-stream",
    )
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_POST
def delete_image(request, image_id):
    img = get_object_or_404(ChatImage, id=image_id, user=request.user)
    room_public_id = img.room.public_id
    try:
        if img.image and os.path.isfile(img.image.path):
            os.remove(img.image.path)
    except Exception:
        pass
    img.delete()

    channel_layer = get_channel_layer()
    async_to_sync(channel_layer.group_send)(
        f"chat_{room_public_id}",
        {"type": "image_deleted", "image_id": image_id},
    )
    return JsonResponse({"ok": True})
