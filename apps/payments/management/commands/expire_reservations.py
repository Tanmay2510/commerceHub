from typing import Any

from django.core.management.base import BaseCommand

from apps.payments.services import expire_reservations


class Command(BaseCommand):
    help = "Cancel unpaid orders older than RESERVATION_TTL_MINUTES and release their stock. Safe to run again."

    def handle(self, *args: Any, **options: Any) -> None:
        self.stdout.write(f"Expired orders: {expire_reservations()}")
