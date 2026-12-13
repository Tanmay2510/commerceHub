import os
from typing import Any

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import Role, User


class Command(BaseCommand):
    help = "Create the first super admin from SUPERADMIN_EMAIL and SUPERADMIN_PASSWORD. Safe to run again."

    def handle(self, *args: Any, **options: Any) -> None:
        # Read from the environment, so the password never appears in the shell history.
        email = os.environ.get("SUPERADMIN_EMAIL", "").strip().lower()
        password = os.environ.get("SUPERADMIN_PASSWORD", "")
        if not email or not password:
            raise CommandError("Set SUPERADMIN_EMAIL and SUPERADMIN_PASSWORD first.")

        existing = User.objects.filter(email=email).first()
        if existing and existing.role != Role.SUPER_ADMIN:
            raise CommandError(f"{email} already exists with the role {existing.role}.")
        if existing:
            self.stdout.write(f"{email} is already a super admin. Nothing changed.")
            return

        try:
            validate_password(password, User(email=email))
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        User.objects.create_superuser(email, password)
        self.stdout.write(self.style.SUCCESS(f"Created super admin {email}."))
