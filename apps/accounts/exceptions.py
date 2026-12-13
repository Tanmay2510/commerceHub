from apps.core.exceptions import DomainError


class EmailAlreadyRegistered(DomainError):
    code = "EMAIL_ALREADY_REGISTERED"
    message = "An account with this email already exists."
    http_status = 409


class WeakPassword(DomainError):
    code = "WEAK_PASSWORD"
    message = "Choose a stronger password."
    http_status = 400


class InvalidCredentials(DomainError):
    code = "INVALID_CREDENTIALS"
    message = "The email or password is incorrect."
    http_status = 401


class AccountInactive(DomainError):
    code = "ACCOUNT_INACTIVE"
    message = "This account has been deactivated. Please contact support."
    http_status = 403


class IncorrectPassword(DomainError):
    code = "INCORRECT_PASSWORD"
    message = "The current password is incorrect."
    http_status = 400


class InvalidResetToken(DomainError):
    code = "INVALID_RESET_TOKEN"
    message = "This password reset token is invalid or has expired."
    http_status = 400


class UserNotFound(DomainError):
    code = "NOT_FOUND"
    message = "Not found."
    http_status = 404


class CannotChangeOwnAccess(DomainError):
    code = "CANNOT_CHANGE_OWN_ACCESS"
    message = "You cannot deactivate yourself or change your own role."
    http_status = 409


class SuperAdminRequired(DomainError):
    code = "SUPER_ADMIN_REQUIRED"
    message = "Only a super admin can change roles or modify other admins."
    http_status = 403
