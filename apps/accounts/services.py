"""Business rules for accounts. Views call these functions; failures are raised as DomainError subclasses."""

import logging
from dataclasses import dataclass
from typing import Any

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.exceptions import (
    AccountInactive,
    CannotChangeOwnAccess,
    EmailAlreadyRegistered,
    IncorrectPassword,
    InvalidCredentials,
    InvalidResetToken,
    SuperAdminRequired,
    UserNotFound,
    WeakPassword,
)
from apps.accounts.models import Address, Role, User

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TokenPair:
    access: str
    refresh: str


# --- Registration, login and profile ---


def register_customer(email: str, password: str, first_name: str = "", last_name: str = "") -> User:
    """There is no role parameter on purpose: public registration can only create customers (A25)."""
    _check_password_strength(password, User(email=email, first_name=first_name, last_name=last_name))
    try:
        # The unique constraint decides, so two registrations at the same moment cannot both succeed (D37).
        with transaction.atomic():
            return User.objects.create_user(email, password, first_name=first_name, last_name=last_name)
    except IntegrityError as exc:
        raise EmailAlreadyRegistered from exc


def login(email: str, password: str) -> TokenPair:
    user = User.objects.filter(email=email.lower()).first()
    if user is None:
        # Hash anyway, so an unknown email takes as long to answer as a wrong password.
        make_password(password)
        raise InvalidCredentials
    if not user.check_password(password):
        raise InvalidCredentials
    # Checked after the password, so only the account's owner learns that it is deactivated.
    if not user.is_active:
        raise AccountInactive

    update_last_login(None, user)
    refresh = RefreshToken.for_user(user)
    return TokenPair(access=str(refresh.access_token), refresh=str(refresh))


def update_profile(user: User, changes: dict[str, Any]) -> User:
    """`changes` holds only fields that ProfileSerializer allows."""
    _save_changes(user, changes, extra_columns=["updated_at"])
    return user


# --- Passwords ---


@transaction.atomic
def change_password(user: User, current_password: str, new_password: str) -> None:
    user = User.objects.select_for_update().get(pk=user.pk)
    if not user.check_password(current_password):
        raise IncorrectPassword
    _set_new_password(user, new_password)


def request_password_reset(email: str) -> None:
    """Returns nothing either way, so the caller cannot reveal whether the email exists."""
    user = User.objects.filter(email=email.lower(), is_active=True).first()
    if user is None:
        return
    token = default_token_generator.make_token(user)
    send_mail(
        subject="Reset your CommerceHub password",
        message=(
            "Use these values to choose a new password. They work once, for one hour.\n\n"
            f"user_id: {user.pk}\n"
            f"token: {token}\n\n"
            "If you did not ask for this, ignore this email."
        ),
        from_email=None,  # Uses DEFAULT_FROM_EMAIL.
        recipient_list=[user.email],
    )


@transaction.atomic
def confirm_password_reset(user_id: int, token: str, new_password: str) -> None:
    # The lock makes a second request with the same token wait. By then the password has changed, so the token is invalid.
    user = User.objects.select_for_update().filter(pk=user_id, is_active=True).first()
    if user is None or not default_token_generator.check_token(user, token):
        raise InvalidResetToken
    _set_new_password(user, new_password)


def _check_password_strength(password: str, user: User) -> None:
    """Runs AUTH_PASSWORD_VALIDATORS. The user is needed to reject passwords similar to their name or email."""
    try:
        validate_password(password, user)
    except ValidationError as exc:
        raise WeakPassword(details={"password": exc.messages}) from exc


def _set_new_password(user: User, new_password: str) -> None:
    _check_password_strength(new_password, user)
    user.set_password(new_password)
    user.save(update_fields=["password", "updated_at"])
    _blacklist_refresh_tokens(user)


def _blacklist_refresh_tokens(user: User) -> None:
    """Log the user out everywhere, in case the old password was stolen."""
    tokens = OutstandingToken.objects.filter(user=user, blacklistedtoken=None)
    BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=token) for token in tokens],
        ignore_conflicts=True,  # A logout at the same moment may have added one already.
    )


# --- Addresses ---


@transaction.atomic
def create_address(user: User, data: dict[str, Any]) -> Address:
    if data.get("is_default"):
        _clear_default_address(user)
    return Address.objects.create(user=user, **data)


@transaction.atomic
def update_address(address: Address, changes: dict[str, Any]) -> Address:
    if changes.get("is_default"):
        _clear_default_address(address.user)
    _save_changes(address, changes)
    return address


def _clear_default_address(user: User) -> None:
    # Locking the user makes two "set as default" requests take turns, instead of one breaking the unique constraint.
    User.objects.select_for_update().get(pk=user.pk)
    user.addresses.filter(is_default=True).update(is_default=False)


# --- Admin user management ---


@transaction.atomic
def update_user_access(actor: User, user_id: int, changes: dict[str, Any]) -> User:
    """Change `is_active` and/or `role` of another user."""
    target = User.objects.select_for_update().filter(pk=user_id).first()
    if target is None:
        raise UserNotFound

    # Ignore values that are already set, so sending the whole form back is harmless.
    changes = {field: value for field, value in changes.items() if getattr(target, field) != value}
    if not changes:
        return target

    if target.pk == actor.pk:
        raise CannotChangeOwnAccess
    if actor.role != Role.SUPER_ADMIN and ("role" in changes or target.role != Role.CUSTOMER):
        raise SuperAdminRequired

    _save_changes(target, changes, extra_columns=["updated_at"])
    logger.info("User %s changed %s of user %s", actor.pk, changes, target.pk)
    return target


def _save_changes(instance: User | Address, changes: dict[str, Any], extra_columns: list[str] | None = None) -> None:
    """Write only the changed columns.

    A plain save() writes every column, so a profile edit could undo a deactivation made a moment earlier.
    """
    for field, value in changes.items():
        setattr(instance, field, value)
    instance.save(update_fields=[*changes, *(extra_columns or [])])
