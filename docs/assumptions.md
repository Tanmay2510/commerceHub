# CommerceHub: assumptions

Where the brief is open to interpretation, this is what the system does. Change one by its number.
A1 to A30 were approved on 13 December 2026. A31 to A37 were added in Slice 2 and approved on 13 December 2026.
A38 to A44 were added in Slice 3 and approved on 14 December 2026.
A45 to A49 were added in Slice 4 and approved on 14 December 2026.
A50 to A56 were added in Slice 5 and approved on 14 December 2026.
A57 to A60 were added in Slice 6a and approved on 14 December 2026.
A61 to A64 were added in Slice 7 and approved on 14 December 2026.
A65 to A70 were added in Slice 8 and approved on 14 December 2026.
A71 to A77 were added in Slice 9 and approved on 14 December 2026.
A78 to A82 were added in Slice 9b and approved on 14 December 2026.
A83 was added in Slice 10 and approved on 14 December 2026.
A84 to A86 were added in Slice 11 and approved on 14 December 2026.
A87 and A88 were added in Slice 12 and approved on 14 December 2026.

## Pricing
- **A1. Currency** is INR only.
- **A2. Tax** is a flat 18% added on top of (subtotal - discount). Shipping is not taxed. The rate is a setting.
- **A3. Shipping** is a flat ₹50, free when (subtotal - discount) is ₹1,000 or more. Both are settings.
- **A4. Rounding** is to 2 decimals with ROUND_HALF_UP, on the discount and tax amounts. Line totals are exact.
- **A5. Discounts** never exceed the subtotal. One coupon per cart.
- **A50. Adding a product that is already in the cart** raises its quantity. Every cart endpoint answers with the whole cart.
- **A51. A cart item that can no longer be bought** (deactivated, or not enough stock) stays in the cart, is still counted in the
  totals, and gets a warning. Checkout will refuse it (A11).
- **A52. A coupon that stops working** stays on the cart with no discount and a warning. It works again if the problem goes away,
  for example when the subtotal is high enough again.
- **A53. Coupon dates:** valid from `valid_from` up to, but not including, `valid_to`.
- **A54. The minimum order value** is compared with the subtotal before discount, tax and shipping.
- **A55. Empty coupon limits** mean unlimited. `max_discount` is only allowed on percentage coupons.
- **A56. Coupon limits in the cart are a preview.** Applying a coupon does not use it up; checkout does, with a safe UPDATE (D17).

## Catalogue
- **A6. Category depth** is at most 2: a category and its subcategories.
- **A7. Product removal** means deactivation. Nothing that an order can reference is ever hard-deleted.
- **A8. Visibility:** a product is public only if it and its category (and the parent category) are active.
- **A38. Moving categories:** a category that has subcategories cannot become a subcategory itself, because that would make a
  third level (A6).
- **A39. Deactivating a category** hides its products but does not change them. Reactivating it brings back exactly the products
  that were active before. A product may be created in an inactive category; it stays hidden.
- **A40. Slugs** are made from the name when none is sent (name + SKU for products). They do not change when the name changes, so
  links keep working. An admin can set one by hand.
- **A41. A duplicate SKU or slug is a 409.** SKUs are compared ignoring case but shown as typed, and may contain only letters,
  digits, dots, hyphens and underscores.
- **A42. A price of 0 is allowed** (the brief says non-negative), for example for free samples.
- **A43. Product images** are JPEG, PNG or WebP, at most 5 MB. They can be uploaded but not yet edited or removed.
- **A83. The public product list contains only the first image** of each product (lowest position, then oldest). The product page has all of
  them. The field is called `images` in both.
- **A44. Filtering by an unknown category id** is a 400, not an empty list. Products are sorted newest first by default.

## Stock and checkout
- **A9. Stock model:** reserved at checkout, held through payment, sold (on-hand drops) when the order is SHIPPED.
- **A10. Reservation lifetime** is 30 minutes for unpaid orders, then the order is cancelled. It is a setting.
- **A11. Checkout is all-or-nothing.** If any item is unavailable the whole checkout is refused and all problem items are listed.
- **A12. Guests** can browse but must log in to use a cart.
- **A13. Billing address** defaults to the shipping address.
- **A14. Low stock** means available <= the product's threshold.
- **A45. New products start with zero stock.** An admin adds the first units with an adjustment, so the ledger explains every unit.
- **A46. The low-stock threshold** is 5 unless changed per product. There is no API endpoint for it; it is edited in Django admin.
- **A47. The low-stock list includes deactivated products,** because they may still have stock in the warehouse.
- **A48. The public sees the exact number available,** but not on-hand or reserved stock.
- **A49. One adjustment** needs a reason and can change at most 1,000,000 units, which catches typing mistakes.

## Orders
- **A57. A coupon that no longer works stops checkout** with the reason, instead of silently charging the full price. The customer
  removes it or fixes the cart.
- **A58. The date in an order number** is the date in India (Asia/Kolkata), like the report dates (A29).
- **A59. Replaying a checkout** returns the order as it is now, not as it was first answered. Keys belong to one user and never
  expire.
- **A60. Customers see why and when a status changed,** but not which admin did it.
- **A15. Customers** can cancel only PENDING or CONFIRMED orders.
- **A16. Admins** can also cancel PROCESSING orders. Nobody can cancel after dispatch.
- **A17. CONFIRMED means paid.** Admins cannot set CONFIRMED or PAYMENT_FAILED by hand.
- **A61. A second cancel is a 409** `INVALID_TRANSITION`, not a repeated 200. Nothing happens twice, and `details.from_status` tells
  the client that the order is already cancelled.
- **A62. Every cancellation and admin status change needs a reason** (at most 255 characters). The customer can read it (A60).
- **A63. Only an admin can move an order** to PROCESSING, SHIPPED, DELIVERED or REFUNDED, or cancel it while PROCESSING. The state
  machine checks this itself, so not even the system (a webhook, the expiry command) can do it.
- **A64. The date filter on admin orders** uses days in India, like the reports (A29). Both end dates are included.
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

- **A65. A webhook for an unknown transaction** gets a 404 and is not recorded, so the provider's retry can still work. This covers an
  event that arrives before we have saved the payment.
- **A66. A webhook with the wrong amount or currency** is recorded and logged as an error, but changes nothing. The answer is 200,
  because a retry would not help. The order stays unpaid until it expires, and a person has to look at the payment.
- **A67. A finished payment never changes again.** A success after a failure for the same payment is ignored and logged.
- **A68. Cancelling an unpaid order leaves its open payment INITIATED,** because the customer may still be paying. The provider's event
  closes it (A22).
- **A69. Repeating an admin refund** returns the refunded payment with 200. An order that is not delivered yet is cancelled instead, or
  delivered first if it is already shipped; until then a refund is a 409.
- **A70. Who refunded and why** is in the order history for a cancelled or delivered order. Refunding a late payment does not change the
  order's status, so there it is only written to the server log.

## Accounts
- **A25. Public registration** creates customers only.
- **A26. Password-reset emails** go to the console/server log, since no mail provider is connected.
- **A27. Browser tokens:** the React app keeps the access token in memory and the refresh token in localStorage. A script injection
  could read localStorage; httpOnly cookies would be safer but need CSRF handling. Recorded as a known trade-off.
- **A31. Token lifetimes:** access 15 minutes, refresh 7 days. Refresh tokens are not rotated. A password-reset token works
  once, for one hour.
- **A32. Changing or resetting a password** blacklists all of that user's refresh tokens, so every device must log in again.
  An access token already issued still works until it expires (at most 15 minutes, D28).
- **A33. Deactivation is immediate.** The user is loaded from the database on every request, so even a valid access token stops
  working. The same is true for a role change.
- **A34. The email cannot be changed** through the profile, because it is the login and a new one would need verifying.
- **A35. Nobody can deactivate themselves or change their own role,** including super admins.
- **A36. Addresses are for customers only.** Admin accounts do not shop. A customer may have no default address.
- **A37. Registration says when an email is taken** (409), as most shops do. Login and password reset never reveal it.

## Reporting
- **A28. Revenue** is the grand total of orders with a SUCCEEDED payment, excluding CANCELLED and REFUNDED orders.
- **A29. Report days and months** use the Asia/Kolkata time zone. Timestamps are stored in UTC.
- **A30. Report date** is the date the order was placed.
- **A71. Dashboard counts:** customers are all accounts with the CUSTOMER role, also deactivated ones. Active products are those with their
  own `is_active` on, even if their category is hidden. Low stock includes deactivated products (A47).
- **A72. Default periods:** daily sales shows the last 30 days, and monthly revenue starts in the same month of last year. The other reports
  cover all time. All of them accept `date_from` and `date_to`, both included.
- **A73. Days and months without sales** are left out of the reports instead of being shown as 0.
- **A74. Best sellers and top categories** count only orders that count as revenue (A28). `sales` is the sum of the line totals, before
  coupon discounts, tax and shipping, because those belong to the whole order. Best sellers are ranked by units, categories by sales.
- **A75. Names in those two reports** are the product's current name and category. The amounts are the ones copied at checkout (D6).
- **A76. The CSV export** contains every order that matches the filters, not one page. Dates are in Indian time. A text cell that starts
  with `=`, `+`, `-`, `@`, a tab or a carriage return gets a `'` in front.

## Django admin
- **A77. Both admin roles can log in** at `/admin/`, with a session cookie that does not work for the API. They can edit categories, products,
  coupons and the low-stock threshold, under the same rules as in the API. Everything else is read-only, users included, because the
  rules on who may change whom are in the API. Nothing can be deleted, and refresh tokens and password hashes are not shown.

## Frontend
- **A78. One Idempotency-Key per attempt** is kept in memory by the page. Pressing the button again sends the same key; another address is a
  new attempt. After a page reload the key is gone. Checkout is still safe then, because the first order emptied the cart. A payment
  continues with the one the API names in `PAYMENT_IN_PROGRESS` (D36).
- **A79. The dashboard offers every status the endpoint accepts** for every order and shows the API's refusal, instead of copying the
  transition table into the UI. Only the customer's cancel button is hidden when it would be pointless.
- **A80. Dates are shown in Indian time** for everyone, like the reports (A29).
- **A81. Logging out reloads the page** at the shop, so nothing of the previous user stays in memory.
- **A82. Admins use two places:** the React pages under `/dashboard` for orders, stock, payments and refunds, user access and product
  images, and Django admin for products, categories, coupons and low-stock thresholds. Only changing a role has no screen; it needs a
  super admin and the API.

## Security and API documentation
- **A84. Limits per IP address:** 10 logins a minute, 20 registrations an hour, and 10 password-reset requests an hour for both steps
  together. Each server process counts for itself (`docs/security.md`).
- **A85. The API documentation is public,** also in production, so evaluators can read it without an account.
- **A86. HSTS starts at one hour** and does not include subdomains. It is raised to a year by a variable once HTTPS has proved to work.

## Deployment
- **A87. Demo data needs a demo.** `seed_demo_data` runs only with `DEBUG` on or the payment simulator on, and refuses a weak password or the one
  from `.env.example`. It creates 60 products, one customer and one admin. The super admin has its own command.
- **A88. Releases are started by hand,** not by every push, so a half-finished commit never goes live by accident.
