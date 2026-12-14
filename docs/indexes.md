# CommerceHub: reporting indexes

Which indexes the dashboard and reports use, what they gained, and which ones were deliberately not added (D24).
The product list is in `docs/performance.md`.

## How this was measured

On 14 December 2026, PostgreSQL 16 in Docker on a laptop, in a separate database that was deleted afterwards: 200,000 orders spread over
two years, 400,000 order items, 200,000 payments, 20,000 customers, 5,000 products. `VACUUM ANALYZE` ran before each round. Each
query ran once to warm the cache and then five times; the table shows the middle time. The plans came from Django itself:

```python
print(services.recent_orders().explain(analyze=True))
```

The exact milliseconds depend on the machine. The change in the plan is what matters.

## Indexes added in Slice 9

| Index | Columns | Size at 200,000 rows | Serves |
|---|---|---|---|
| `order_created` | `orders_order (created_at, id)` | 6 MB | Newest orders (dashboard, admin list, Django admin, CSV), and every report with a date range |
| `payment_created` | `payments_payment (created_at, id)` | 6 MB | Newest payments (dashboard, admin list, Django admin) |

Why the existing indexes did not help: `(user, created_at)` and `(status, created_at)` are sorted by user or status first. Like a
phone book sorted by surname, they cannot find everybody by first name.

Why `id` is in there: the lists sort by `created_at` and then `id`, so that two orders from the same moment keep a fixed order. With both
columns in the index, PostgreSQL reads the last ten entries backwards and stops. No sorting is needed.

| Query | Before | After | Plan change |
|---|---|---|---|
| 10 newest orders | 199.6 ms | 0.14 ms | Full scan and sort -> index read backwards |
| 10 newest payments | 107.2 ms | 0.21 ms | Full scan and sort on disk -> index read backwards |
| Daily sales, 30 days | 38.8 ms | 14.8 ms | Full scan -> index finds the 8,083 orders of the period |
| Order statuses, 30 days | 23.6 ms | 2.8 ms | Same |
| CSV rows, 30 days | 35.9 ms | 12.4 ms | Same |
| Top categories, 30 days | 88.1 ms | 64.2 ms | Same for orders, but all order items are still read |
| Best sellers, 30 days | 127.9 ms | 111.4 ms | Same |
| Monthly revenue, 12 months | 127.6 ms | 115.6 ms | None: still a full scan, so the difference is noise |
| Best sellers, all time | 436.4 ms | 425.7 ms | None, noise |
| Total revenue | 107.3 ms | 105.4 ms | None, noise |

**The price:** every new order and payment also writes to one more index.

### The 10 newest orders

`SELECT ... FROM orders_order JOIN accounts_user ... ORDER BY created_at DESC, id DESC LIMIT 10`

Before (worker details left out):
```
Limit (actual time=195.225..199.481 rows=10 loops=1)
  ->  Gather Merge (actual time=195.223..199.477 rows=10 loops=1)
        ->  Sort (actual time=186.515..186.517 rows=7 loops=3)
              Sort Key: orders_order.created_at DESC, orders_order.id DESC
              ->  Hash Join (actual time=19.388..103.857 rows=66667 loops=3)
                    ->  Parallel Seq Scan on orders_order (actual time=0.013..14.119 rows=66667 loops=3)
                    ->  Hash (actual time=19.064..19.065 rows=20000 loops=3)
                          ->  Seq Scan on accounts_user (actual time=0.024..8.473 rows=20000 loops=3)
Execution Time: 199.562 ms
```
After:
```
Limit (actual time=0.029..0.064 rows=10 loops=1)
  ->  Nested Loop (actual time=0.028..0.062 rows=10 loops=1)
        ->  Index Scan Backward using order_created on orders_order (actual time=0.013..0.015 rows=10 loops=1)
        ->  Memoize (actual time=0.004..0.004 rows=1 loops=10)
              ->  Index Scan using accounts_user_pkey on accounts_user (actual time=0.003..0.003 rows=1 loops=10)
Execution Time: 0.140 ms
```

### The 10 newest payments

Before (worker details left out):
```
Limit (actual time=99.252..105.102 rows=10 loops=1)
  ->  Nested Loop (actual time=99.251..105.100 rows=10 loops=1)
        ->  Nested Loop (actual time=99.238..105.028 rows=10 loops=1)
              ->  Gather Merge (actual time=99.213..104.982 rows=10 loops=1)
                    ->  Sort (actual time=95.315..95.352 rows=274 loops=2)
                          Sort Key: payments_payment.created_at DESC, payments_payment.id DESC
                          Sort Method: external merge  Disk: 11704kB
                          ->  Parallel Seq Scan on payments_payment (actual time=0.009..25.714 rows=100000 loops=2)
              ->  Index Scan using orders_order_pkey on orders_order (actual time=0.003..0.003 rows=1 loops=10)
        ->  Memoize (actual time=0.004..0.004 rows=1 loops=10)
              ->  Index Scan using accounts_user_pkey on accounts_user (actual time=0.003..0.003 rows=1 loops=10)
Execution Time: 107.213 ms
```
After:
```
Limit (actual time=0.039..0.092 rows=10 loops=1)
  ->  Nested Loop (actual time=0.037..0.089 rows=10 loops=1)
        ->  Nested Loop (actual time=0.027..0.047 rows=10 loops=1)
              ->  Index Scan Backward using payment_created on payments_payment (actual time=0.015..0.017 rows=10 loops=1)
              ->  Index Scan using orders_order_pkey on orders_order (actual time=0.002..0.002 rows=1 loops=10)
        ->  Memoize (actual time=0.003..0.004 rows=1 loops=10)
              ->  Index Scan using accounts_user_pkey on accounts_user (actual time=0.003..0.003 rows=1 loops=10)
Execution Time: 0.206 ms
```

### Daily sales over 30 days

The grouping on top is the same in both. This is the part that finds the orders.

Before:
```
->  Nested Loop Semi Join (actual time=23.113..30.780 rows=1869 loops=3)
      ->  Parallel Seq Scan on orders_order (actual time=22.900..24.231 rows=2147 loops=3)
            Filter: ((status <> ALL ('{CANCELLED,REFUNDED}')) AND (created_at >= '2026-11-14 18:30:00+00'))
            Rows Removed by Filter: 64520
      ->  Index Only Scan using payment_one_succeeded_per_order on payments_payment u0 (rows=1 loops=6441)
Execution Time: 38.818 ms
```
After:
```
->  Nested Loop Semi Join (actual time=0.501..6.395 rows=1869 loops=3)
      ->  Parallel Bitmap Heap Scan on orders_order (actual time=0.329..1.214 rows=2147 loops=3)
            Filter: (status <> ALL ('{CANCELLED,REFUNDED}'))
            ->  Bitmap Index Scan on order_created (actual time=0.743..0.743 rows=8083 loops=1)
                  Index Cond: (created_at >= '2026-11-14 18:30:00+00')
      ->  Index Only Scan using payment_one_succeeded_per_order on payments_payment u0 (rows=1 loops=6441)
Execution Time: 14.816 ms
```

`2026-11-14 18:30 UTC` is midnight in India. The filter compares `created_at` itself with two fixed moments. Written as
`TruncDate(created_at) >= ...`, the plain index could not be used, because the calculated date is not what it stores.

## Existing indexes that the reports reuse

| Index | Added for | What the reports use it for |
|---|---|---|
| `payment_one_succeeded_per_order` (partial unique) | One successful payment per order (D36) | "Does this order have a SUCCEEDED payment?" without reading the payments table |
| `order_once_per_idempotency_key` (unique: user, key) | Safe checkout retries (D15) | One customer's purchase history (0.1 ms). PostgreSQL chose it over `order_user_created`, which starts with the user too |

## Indexes not added

- **Monthly revenue, total revenue and best sellers of all time.** They read most of the orders, and then reading the whole table is faster
  than jumping through an index. The next step would be a summary table per day (section I of `docs/decisions.md`), not an index.
- **Low stock.** It compares columns with each other (`on_hand - reserved <= low_stock_threshold`). With 5,000 products the list takes 2 to 3 ms.
- **Django admin search and `?search=`.** They look for text in the middle of a value, which a normal index cannot help with.
