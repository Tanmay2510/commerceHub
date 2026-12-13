from apps.core.exceptions import DomainError


class EmptyCart(DomainError):
    code = "EMPTY_CART"
    message = "The cart is empty."
    http_status = 400


class AddressNotFound(DomainError):
    code = "ADDRESS_NOT_FOUND"
    message = "You have no address with this id."
    http_status = 404


class IdempotencyKeyReused(DomainError):
    code = "IDEMPOTENCY_KEY_REUSED"
    message = "This Idempotency-Key was already used for a different request."
    http_status = 422


class ItemsUnavailable(DomainError):
    code = "ITEMS_UNAVAILABLE"
    message = "Some items in the cart can no longer be bought."
    http_status = 409


class InvalidTransition(DomainError):
    code = "INVALID_TRANSITION"
    message = "The order cannot be changed to this status."
    http_status = 409
