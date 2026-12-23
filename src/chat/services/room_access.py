ROOM_ACCESS_SESSION_KEY = "room_access_permissions"


def _access_key(room):
    # The id is part of the key so that a purged room's members don't keep access
    # when someone later creates a new room with the same name.
    return f"{room.pk}:{room.name}"


def has_room_access(session, room):
    return _access_key(room) in session.get(ROOM_ACCESS_SESSION_KEY, [])


def grant_room_access(session, room):
    allowed_rooms = set(session.get(ROOM_ACCESS_SESSION_KEY, []))
    allowed_rooms.add(_access_key(room))
    session[ROOM_ACCESS_SESSION_KEY] = sorted(allowed_rooms)
    session.modified = True
