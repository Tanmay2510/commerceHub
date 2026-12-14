"""The only code that changes `order.status` (D18). The same rules as a table: docs/plan.md, "Order transitions"."""

from django.db import transaction

from apps.accounts.models import Role, User
from apps.inventory import services as inventory_services
from apps.orders.exceptions import InvalidTransition
from apps.orders.models import Order, OrderStatus, OrderStatusHistory
from apps.payments.refunds import refund_order

# Every allowed move. An empty set means the status is final.
TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PENDING: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED, OrderStatus.PAYMENT_FAILED},
    OrderStatus.CONFIRMED: {OrderStatus.PROCESSING, OrderStatus.CANCELLED},
    OrderStatus.PROCESSING: {OrderStatus.SHIPPED, OrderStatus.CANCELLED},
    OrderStatus.SHIPPED: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: {OrderStatus.REFUNDED},
    OrderStatus.CANCELLED: set(),
    OrderStatus.PAYMENT_FAILED: set(),
    OrderStatus.REFUNDED: set(),
}

# The moves from the table above that need an admin. The others may also come from the customer or the system.
ADMIN_ONLY: set[tuple[OrderStatus, OrderStatus]] = {
    (OrderStatus.CONFIRMED, OrderStatus.PROCESSING),
    (OrderStatus.PROCESSING, OrderStatus.SHIPPED),
    (OrderStatus.PROCESSING, OrderStatus.CANCELLED),
    (OrderStatus.SHIPPED, OrderStatus.DELIVERED),
    (OrderStatus.DELIVERED, OrderStatus.REFUNDED),
}

# What the admin endpoint offers. CONFIRMED and PAYMENT_FAILED come only from payments (D38).
ADMIN_TARGETS = [
    OrderStatus.PROCESSING,
    OrderStatus.SHIPPED,
    OrderStatus.DELIVERED,
    OrderStatus.CANCELLED,
    OrderStatus.REFUNDED,
]


@transaction.atomic
def transition(order: Order, to_status: OrderStatus, actor: User | None, reason: str) -> Order:
    """Move an order to a new status, with its stock effect and history row. All of it happens or none of it.

    `actor` is None when the system does it, for example a payment webhook.
    Use the returned order: the one passed in was read before the lock and keeps its old status.
    """
    # A second request for the same order waits here, and then sees the status the first one left behind.
    order = Order.objects.select_for_update().get(pk=order.pk)
    from_status = OrderStatus(order.status)
    _check_allowed(from_status, to_status, actor)

    order.status = to_status
    order.save(update_fields=["status", "updated_at"])
    OrderStatusHistory.objects.create(
        order=order, from_status=from_status, to_status=to_status, actor=actor, reason=reason
    )
    on_status_change(order, to_status, actor, reason)
    return order


def on_status_change(order: Order, to_status: OrderStatus, actor: User | None, reason: str) -> None:
    """Everything else that has to happen with a status change. Runs inside transition()'s transaction.

    The old status does not matter: in every status that can lead to a release or a sale, the stock is still reserved.
    """
    # Before the stock, because payments are locked before inventory (D34).
    if to_status == OrderStatus.CANCELLED:
        on_order_cancelled(order, actor, reason)
    elif to_status == OrderStatus.REFUNDED:
        refund_order(order, actor, reason)

    if to_status in (OrderStatus.CANCELLED, OrderStatus.PAYMENT_FAILED):
        change_stock = inventory_services.release
    elif to_status == OrderStatus.SHIPPED:
        change_stock = inventory_services.commit_sale
    else:
        return

    for item in order.items.order_by("product_id"):  # Ascending, so two orders cannot deadlock (D12).
        change_stock(item.product_id, item.quantity, f"order:{order.pk}")


def on_order_cancelled(order: Order, actor: User | None, reason: str) -> None:
    """A paid order gets its money back at once (A21). An unpaid one has nothing to refund."""
    refund_order(order, actor, reason)


def _check_allowed(from_status: OrderStatus, to_status: OrderStatus, actor: User | None) -> None:
    details = {"from_status": from_status, "to_status": to_status}
    if to_status not in TRANSITIONS[from_status]:
        raise InvalidTransition(
            f'An order that is "{from_status.label}" cannot be changed to "{to_status.label}".', details
        )
    is_admin = actor is not None and actor.role in (Role.ADMIN, Role.SUPER_ADMIN)
    if (from_status, to_status) in ADMIN_ONLY and not is_admin:
        raise InvalidTransition(
            f'Only an admin can change an order from "{from_status.label}" to "{to_status.label}".', details
        )
