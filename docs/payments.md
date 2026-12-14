# Payments: the simulator, and what a real provider would change

The code is in `apps/payments`: `services.py` (rules), `gateway.py` (the pretend provider), `refunds.py`.

## How it works now

1. The customer calls `POST /api/payments/` with an `Idempotency-Key`. The server creates an INITIATED payment for the order's own
   total and returns a `transaction_ref`.
2. The customer pays at the provider. Here, `POST /api/payments/simulate/{transaction_ref}/` plays that part (D20).
3. The provider sends a signed event to `POST /api/payments/webhook/`. Only this event can finish a payment. The simulator calls the same
   function as the webhook endpoint, with a really signed body.

| Event | Order was | Payment | Refund | Order becomes | Stock |
|---|---|---|---|---|---|
| success | PENDING | SUCCEEDED | NONE | CONFIRMED | stays reserved |
| failure | PENDING | FAILED | NONE | PAYMENT_FAILED | released |
| success | CANCELLED (also by expiry) | SUCCEEDED | REFUND_PENDING | no change | no change |
| failure | CANCELLED | FAILED | NONE | no change | no change |
| anything, payment not INITIATED | any | no change | no change | no change | no change |
| wrong amount or currency | any | no change | no change | no change | no change |

### What the webhook answers

| Answer | When | Will the provider retry? |
|---|---|---|
| 200 `processed`, `refund_pending` | The event did something | No |
| 200 `duplicate` | We have this `event_id` already | No |
| 200 `ignored` | Another event already finished this payment | No |
| 200 `amount_mismatch` | Recorded and logged as an error for a person to check. A retry would not help | No |
| 400 | Bad signature or unreadable body. Nothing is saved | Yes, until it gives up |
| 404 | Unknown `transaction_ref`. Nothing is saved, so a later retry can succeed | Yes |
| 500 | We crashed. Everything is rolled back, including the event row | Yes |

### Why a repeated event is harmless

In one transaction, the handler inserts the `WebhookEvent`, locks the order, locks the payment, checks and changes. There are three guards:

1. **The unique `event_id`.** The same event twice: the second insert fails and the answer is `duplicate`. If both arrive at the same
   moment, the second insert waits until the first transaction has ended.
2. **The payment status, read under the lock.** Two *different* events for one payment: the second sees that it is no longer INITIATED.
3. **Database constraints.** One SUCCEEDED payment per order, and one RELEASE per order and product in the stock ledger.

The event row is part of the same transaction on purpose. If it were saved first and the server then crashed, the retry would be called a
duplicate and the payment would be lost.

### Reservation expiry

`python manage.py expire_reservations` cancels PENDING orders older than `RESERVATION_TTL_MINUTES` (30). Something has to run it every few
minutes (D23). If a customer pays just after expiry, the order stays cancelled and the payment waits for a refund (D22).

### Refunds

Refunds are full and simulated. Cancelling a paid order refunds it at once. Admins refund delivered orders and late payments with
`POST /api/admin/payments/{id}/refund/`. All of them end in `refund_payment()`, which does nothing the second time.

## Connecting a real provider

`gateway.py` would be replaced, and the rules in `services.py` would mostly stay. The points that matter:

**1. Verify the signature on the raw body.** The signature covers bytes. Parsing the JSON and writing it out again can change spaces or key
order, and then a genuine event fails. That is why the view passes `request.body`, as you would use `express.raw()` in Express.

| | Razorpay | Stripe |
|---|---|---|
| Header | `X-Razorpay-Signature` | `Stripe-Signature` |
| Signed | The raw body, HMAC-SHA256 with the webhook secret | Timestamp + `.` + raw body, HMAC-SHA256 |
| Id for spotting duplicates | `x-razorpay-event-id` header | The event's `id` |
| Must answer within | 5 seconds | Not stated on the page I read; it says to answer quickly |
| Retries | For 24 hours with growing pauses, then the webhook is disabled | For up to 3 days with growing pauses (live mode) |
| Order of events | Not guaranteed | Not guaranteed |

I would use the provider's own library to check the signature. Stripe's timestamp also limits replay of old events; our simulator has none,
and relies on `event_id` alone.

**2. Expect repeats, and answer 2xx quickly.** Providers deliver *at least once*. If our 200 gets lost or is too slow, the event comes again
although we handled it, so the handler must be idempotent. Ours only does a few short queries. Slow work, such as emails, must not happen
before the answer; at a larger scale the endpoint would save the event, answer, and let a worker process it.

**3. Check the amount and currency** against our own order. A valid signature proves who sent the event, not that the customer paid
the right sum. Razorpay uses the smallest unit (₹299 is `29900`), so the gateway must convert, with `Decimal` and never float.

**4. Never trust the browser's success redirect.** Anyone can open `/payment/success?order=12`, and an honest customer may close the tab
before it loads. The success page should only ask our API for the status. Only the webhook, or a server-to-server request to the provider,
may confirm the order.

**5. Do not call the provider while holding a lock.** Here `gateway.initiate()` only makes up a string, so it can run inside the transaction.
A real network call must not. The steps become: save the INITIATED payment and commit, call the provider with our payment id as
*its* idempotency key, then save the reference. An event that arrives in between gets a 404 and is retried.

**6. Refunds become asynchronous.** Set REFUND_PENDING, ask the provider after the commit, and set REFUNDED when its refund event arrives.
The status for that already exists.

**7. Reconcile.** A scheduled job should ask the provider about payments that stay INITIATED, because webhooks can be lost for good.
This also matters for a payment that failed first and then succeeded: our handler ignores the second event, so with a provider that allows
this, it would need a rule of its own.

## What I verified and what I did not

Read on 14 December 2026: the Razorpay pages [Validate and test webhooks](https://razorpay.com/docs/webhooks/validate-test/),
[best practices](https://razorpay.com/docs/webhooks/best-practices/), [about webhooks](https://razorpay.com/docs/webhooks/) and
[Python integration](https://razorpay.com/docs/payments/server-integration/python/integration-steps/), and Stripe's
[webhooks page](https://docs.stripe.com/webhooks). The Stripe page was only partly readable: its signing details (`timestamp.body`) come from
a summary of the rest, so check them again before relying on them.

**Not verified:**
- Nothing was tested against a real Razorpay or Stripe account, not even in test mode.
- The names and contents of the refund events, for both.
- Stripe's exact time limit, its amount unit, and whether it disables an endpoint that keeps failing.
- Razorpay's exact number of retries and the pauses between them.
- How either one's idempotency keys behave when a payment or refund is created.
- Whether either one can report success for a payment after reporting failure (point 7).
