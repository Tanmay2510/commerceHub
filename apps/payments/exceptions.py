from apps.core.exceptions import DomainError


class OrderNotFound(DomainError):
    code = "ORDER_NOT_FOUND"
    message = "You have no order with this id."
    http_status = 404


class OrderNotPayable(DomainError):
    code = "ORDER_NOT_PAYABLE"
    message = "Only a pending order can be paid."
    http_status = 409


class PaymentInProgress(DomainError):
    code = "PAYMENT_IN_PROGRESS"
    message = "This order already has an open payment. Finish that one first."
    http_status = 409


class PaymentNotRefundable(DomainError):
    code = "PAYMENT_NOT_REFUNDABLE"
    message = (
        "Only the payment of a delivered order, or one with a pending refund, can be refunded. "
        "Cancel the order instead if it has not been shipped."
    )
    http_status = 409


class InvalidSignature(DomainError):
    code = "INVALID_SIGNATURE"
    message = "The webhook signature is missing or wrong."
    http_status = 400


class InvalidWebhookBody(DomainError):
    code = "INVALID_WEBHOOK_BODY"
    message = "The webhook body is not valid JSON."
    http_status = 400


class UnknownTransaction(DomainError):
    code = "UNKNOWN_TRANSACTION"
    message = "There is no payment with this transaction reference."
    http_status = 404
