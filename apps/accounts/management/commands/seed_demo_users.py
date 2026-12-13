import os
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import Role, User

DEMO_USERS = {
    "superadmin@demo.example": Role.SUPER_ADMIN,
    "admin@demo.example": Role.ADMIN,
    "customer@demo.example": Role.CUSTOMER,
}


class Command(BaseCommand):
    help = "Development only: create one user per role with the password in DEMO_USER_PASSWORD. Safe to run again."

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEBUG:
            raise CommandError("seed_demo_users only runs in development (DEBUG=True).")
        password = os.environ.get("DEMO_USER_PASSWORD", "")
        if not password:
            raise CommandError("Set DEMO_USER_PASSWORD first.")

        for email, role in DEMO_USERS.items():
            if User.objects.filter(email=email).exists():
                self.stdout.write(f"{email} already exists. Nothing changed.")
            else:
                User.objects.create_user(email, password, role=role, first_name="Demo", last_name=role.label)
                self.stdout.write(self.style.SUCCESS(f"Created {email} ({role})."))
