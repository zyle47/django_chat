from django.core.management import call_command
from django.core.management.base import BaseCommand

COMMANDS = (
    "cleanup_expired_messages",
    "cleanup_expired_dms",
    "cleanup_expired_images",
    "cleanup_expired_friend_requests",
    "purge_deactivated_rooms",
    "clearsessions",
)


class Command(BaseCommand):
    help = (
        "Delete everything that has expired. The container runs this every 5 minutes."
    )

    def handle(self, *args, **options):
        failed = []
        for name in COMMANDS:
            try:
                call_command(name, stdout=self.stdout, stderr=self.stderr)
            except Exception as exc:  # one failure must not keep other data alive
                failed.append(name)
                self.stderr.write(f"{name}: {type(exc).__name__}")
        if failed:
            raise SystemExit(1)
