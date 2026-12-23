#!/bin/bash
set -e

export DJANGO_SETTINGS_MODULE=djchat.settings

python manage.py migrate --noinput
python manage.py collectstatic --noinput --clear

# Expired messages, DMs, images and sessions are deleted here, so no cron job is needed.
(
    while true; do
        python manage.py cleanup_expired > /dev/null || true
        sleep 300
    done
) &

# -v 0: no access log. It would record who opened a chat with whom, and when.
exec daphne -v 0 -b 0.0.0.0 -p 8000 djchat.asgi:application
