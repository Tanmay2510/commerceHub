# CommerceHub: assumptions

Where the brief is open to interpretation, this is what the system does. Change one by its number.
A1 to A30 were approved on 13 December 2026.

## Pricing
- **A1. Currency** is INR only.
- **A2. Tax** is a flat 18% added on top of (subtotal - discount). Shipping is not taxed. The rate is a setting.
- **A3. Shipping** is a flat ₹50, free when (subtotal - discount) is ₹1,000 or more. Both are settings.
- **A4. Rounding** is to 2 decimals with ROUND_HALF_UP, on the discount and tax amounts. Line totals are exact.
- **A5. Discounts** never exceed the subtotal. One coupon per cart.

## Catalogue
- **A6. Category depth** is at most 2: a category and its subcategories.
- **A7. Product removal** means deactivation. Nothing that an order can reference is ever hard-deleted.
- **A8. Visibility:** a product is public only if it and its category (and the parent category) are active.

## Stock and checkout
- **A9. Stock model:** reserved at checkout, held through payment, sold (on-hand drops) when the order is SHIPPED.
- **A10. Reservation lifetime** is 30 minutes for unpaid orders, then the order is cancelled. It is a setting.
- **A11. Checkout is all-or-nothing.** If any item is unavailable the whole checkout is refused and all problem items are listed.
- **A12. Guests** can browse but must log in to use a cart.
- **A13. Billing address** defaults to the shipping address.
- **A14. Low stock** means available <= the product's threshold.

## Orders
- **A15. Customers** can cancel only PENDING or CONFIRMED orders.
- **A16. Admins** can also cancel PROCESSING orders. Nobody can cancel after dispatch.
- **A17. CONFIRMED means paid.** Admins cannot set CONFIRMED or PAYMENT_FAILED by hand.
- **A18. A cancelled order does not give the coupon use back.** This stops a limited coupon being recycled.

## Payments and refunds
- **A19. A failed payment ends the order** (PAYMENT_FAILED) and releases the stock. The customer builds a new cart to try again.
- **A20. Refunds** are full refunds only, and simulated.
- **A21. Cancelling a paid order** refunds it at once in the simulator.
- **A22. A payment that succeeds after the order was cancelled or expired** is recorded as SUCCEEDED with refund REFUND_PENDING.
  The order is not revived, because its stock may already be sold. An admin then processes the refund.
- **A23. Refunding a DELIVERED order** moves it to REFUNDED. Stock is not added back automatically, because returned goods
  need checking first; an admin uses a stock adjustment.
- **A24. The payment simulator** is deliberately enabled on the demo deployment so evaluators can pay. It would be off with a
  real provider.

## Accounts
- **A25. Public registration** creates customers only.
- **A26. Password-reset emails** go to the console/server log, since no mail provider is connected.
- **A27. Browser tokens:** the React app keeps the access token in memory and the refresh token in localStorage. A script injection
  could read localStorage; httpOnly cookies would be safer but need CSRF handling. Recorded as a known trade-off.

## Reporting
- **A28. Revenue** is the grand total of orders with a SUCCEEDED payment, excluding CANCELLED and REFUNDED orders.
- **A29. Report days and months** use the Asia/Kolkata time zone. Timestamps are stored in UTC.
- **A30. Report date** is the date the order was placed.
