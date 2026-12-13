from apps.core.exceptions import DomainError


class InsufficientStock(DomainError):
    code = "INSUFFICIENT_STOCK"
    message = "There is not enough available stock."
    http_status = 409


class InsufficientReservation(DomainError):
    code = "INSUFFICIENT_RESERVATION"
    message = "Fewer units are reserved than this would release or sell."
    http_status = 409


class StockMovementAlreadyRecorded(DomainError):
    code = "STOCK_MOVEMENT_ALREADY_RECORDED"
    message = "This stock change was already made for this reference."
    http_status = 409


class InvalidQuantity(DomainError):
    code = "INVALID_QUANTITY"
    message = "The quantity is not valid."
    http_status = 400


class InventoryNotFound(DomainError):
    code = "NOT_FOUND"
    message = "Not found."
    http_status = 404
