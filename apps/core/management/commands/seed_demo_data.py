import os
from typing import Any

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Role, User
from apps.catalog.models import Product

PRODUCT_COUNT = 60
DEMO_USERS = {
    "admin@demo.example": Role.ADMIN,
    "customer@demo.example": Role.CUSTOMER,
}


class Command(BaseCommand):
    help = "Demo only: categories, products with stock, one admin and one customer. Safe to run again."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        # The payment simulator is only ever on for a demo (A24), so a real shop can never get these accounts by accident.
        if not (settings.DEBUG or settings.ENABLE_PAYMENT_SIMULATOR):
            raise CommandError("seed_demo_data only runs in development, or with ENABLE_PAYMENT_SIMULATOR=true.")
        # Read from the environment, so the password is never in the code or in the shell history.
        password = os.environ.get("DEMO_USER_PASSWORD", "")
        if password == "replace-me":  # Everybody can read .env.example, so everybody would know the admin's password.
            raise CommandError("DEMO_USER_PASSWORD still has the value from .env.example. Choose your own.")
        try:
            validate_password(password)  # The demo is on the internet, so a weak password is refused here too.
        except ValidationError as exc:
            raise CommandError(f"DEMO_USER_PASSWORD: {' '.join(exc.messages)}") from exc

        self.create_users(password)
        if Product.objects.exists():
            self.stdout.write("There are products already. None added.")
        else:
            call_command("seed_products", count=PRODUCT_COUNT, stdout=self.stdout)

    def create_users(self, password: str) -> None:
        for email, role in DEMO_USERS.items():
            if User.objects.filter(email=email).exists():
                self.stdout.write(f"{email} already exists. Nothing changed.")
            else:
                User.objects.create_user(email, password, role=role, first_name="Demo", last_name=role.label)
                self.stdout.write(self.style.SUCCESS(f"Created {email} ({role})."))
