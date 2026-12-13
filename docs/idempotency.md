# Idempotency: one purchase, however often the request arrives

*Idempotent* means that doing something twice has the same effect as doing it once. The code is `checkout()` in
`apps/orders/services.py`.

## The problem

A customer presses "Place order". The server creates the order, but the reply is lost because the phone changed network. The app
cannot tell "it failed" from "it worked and I did not hear", so it has to try again. Double clicks and automatic retries cause the same
thing. Without protection there are two orders, stock is reserved twice and the coupon is used twice.

Disabling the button helps the user, but it is not a guarantee: the server still has to cope with the second request.

## The design (D15)

The client makes one random key per purchase attempt and sends it with every retry of that attempt:

```
POST /api/checkout/
Idempotency-Key: 5f0c7a52-9d0e-4a39-8f5b-0d2b1a6f7c11

{"shipping_address_id": 3}
```

The key is stored on the order, with a unique constraint on (user, idempotency_key).

| Request | Answer |
|---|---|
| New key | 201 and the new order |
| Same key, same body | 200 and the same order. Nothing else happens |
| Same key, different body | 422 `IDEMPOTENCY_KEY_REUSED`, because that is a bug in the client |
| No key, or not 8 to 64 characters | 400 `IDEMPOTENCY_KEY_INVALID` |

A replay returns the order as it is **now**. If it was paid in between, the status says so.

### Two duplicates at the same moment

Looking for an existing order first is not enough: both requests could look, both find nothing, and both continue. So checkout starts by
locking the user's cart row:

1. Request A locks the cart. Request B asks for the same lock and waits.
2. A finds no order for the key, creates it, empties the cart and commits. The lock is released.
3. B continues, looks for the key, finds A's order and returns it with 200.

Every user has exactly one cart row that is never deleted, so there is always something to lock. Different users do not wait for
each other.

The unique constraint is the last line of defence. If someone removed the lock, the second insert would fail and its whole transaction
would roll back, so there still would not be two orders.

### A failed checkout does not use up the key

The key is saved in the same transaction as the order. If checkout fails, for example because stock ran out, both disappear. The
customer can fix the cart and try again with the same key.

### The fingerprint (D35)

The fingerprint is a hash of what the client sent: the two address ids, after filling in the default billing address. It only exists to catch
a key that is reused for a different request.

The cart contents are deliberately **not** part of it. A successful checkout empties the cart, so an honest retry would produce a
different fingerprint and get a 422 instead of its order.

The price of that choice: if a client refills the cart and wrongly reuses an old key, it gets the *old* order back. The new cart stays
untouched. Clients must create a new key for each purchase.

## The alternative: a separate IdempotencyKey table

Many payment APIs store every key in its own table, with the request hash and the saved response:

| | Key on the order (chosen) | Separate table |
|---|---|---|
| Extra tables | None | One, plus a job that deletes old keys |
| Works for | Actions that create one row: an order, a payment | Any endpoint |
| What a replay returns | The current order | The exact saved response |
| Can it disagree with the order? | No, it is the same row | Only if it is written in a different transaction |
| Requests still in progress | The cart lock makes the second one wait | Needs its own "in progress" state |
| Keys expire | Never | After a chosen time |

I need this for two actions, and each creates one row, so a column and a constraint are enough. With many different idempotent endpoints,
or actions that create no row, I would move to the separate table.

I also rejected keeping the keys in Redis. It would be a second system that can disagree with the database (D2).
