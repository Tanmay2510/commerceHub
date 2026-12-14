# CommerceHub: a fast product list

How `GET /api/products/` was measured and improved in Slice 10 (D26, D40). Indexes for the dashboard and reports are in
`docs/indexes.md`.

## How this was measured

On 14 December 2026, PostgreSQL 16 in Docker on a laptop, in a separate database that was deleted afterwards:
`seed_products --count 5000`, plus four images per product (the seed command makes none), then `VACUUM ANALYZE`.

- **Request time** is the whole request through Django's test client, without a network: the middle of 15 runs. It moves by several
  milliseconds between runs, because most of it is Python building objects and JSON.
- **Query time** is the execution time from `EXPLAIN ANALYZE`: the middle of 7 runs. This is the part that grows with the table.

## Before and after

| Request | Queries before | Queries after | Request before | Request after |
|---|---|---|---|---|
| First page (20) | 3 | 3 | 59 ms | 33 ms |
| `page_size=100` | 3 | 3 | 131 ms | 73 ms |
| `ordering=price` | 3 | 3 | 50 ms | 29 ms |
| `search=lamp` | 3 | 3 | 68 ms | 35 ms |
| `search=seed-004321` (one match) | 3 | 3 | 70 ms | 39 ms |
| `search=zzzzzz` (no match) | 1 | 1 | 34 ms | 8 ms |
| A category | 4 | 4 | 27 ms | 21 ms |
| `page=250` (the last) | 3 | 3 | 55 ms | 40 ms |

The response of the first page went from 14 KB to 8 KB, because it has one image per product instead of four.

The number of queries was already constant: earlier slices used `select_related` and `prefetch_related` from the start. The
queries themselves were the problem. Each one read all 5,000 products to show 20.

| Query | Before | After | What PostgreSQL does now |
|---|---|---|---|
| Newest first (default) | 19.6 ms | 0.4 ms | Reads `product_created` from the end and stops after 20 |
| Price, low to high | 11.6 ms | 0.2 ms | `product_price` |
| Price, high to low | 12.0 ms | 0.1 ms | `product_price`, from the end |
| Name | 16.8 ms | 0.2 ms | `product_name` |
| Price between 500 and 600 | 2.2 ms | 1.2 ms | `product_price` finds the 49 products |
| Subcategory, newest first | 5.6 ms | 0.4 ms | `product_created`, skipping other categories |
| Search, one match | 10.7 ms | 0.3 ms | The three search indexes |
| Search, no match | 22.2 ms | 0.1 ms | The three search indexes |
| Counting the matches of "lamp" | 23.1 ms | 0.9 ms | The three search indexes |
| Counting all products | 8.1 ms | 4.4 ms | Still reads the whole table. No index helps; the difference is noise |
| Page 250 | 25.2 ms | 21.4 ms | Still reads the whole table, see "Pagination" |

## What was changed

1. **Three indexes for sorting:** `(created_at, id)`, `(price, id)` and `(name, id)`. An index can be read from either end, so one serves
   both directions. The list sorts by "price, then newest id". For low-to-high prices the index order of the ids is the wrong way
   round, so PostgreSQL sorts each group of equal prices, which is a handful of rows (`Incremental Sort` in the plan).
2. **Three indexes for searching** (D40), explained below.
3. **Only the first image** of each product in the list. The detail page still has all of them. The query uses `DISTINCT ON`:
   sort the images by product and position, and keep the first row of each product.

Already there, and kept:

- **Category** is loaded by `select_related`, a JOIN in the same query.
- **Stock** is `available`, calculated by the database through a JOIN. `select_related("inventory")` would add nothing: the list
  shows only that one number, so the stock row itself is not loaded.
- **The page size** is 20, and at most 100. A larger `page_size` is reduced to 100, so nobody can ask for the whole table.

## Search

`?search=lamp` finds the text anywhere in the name, the SKU or the description. Django writes it as
`UPPER(name) LIKE UPPER('%lamp%')`. A normal index is sorted from the first letter, like a dictionary. It cannot find words with "lamp" in
the middle.

The `pg_trgm` extension cuts every text into pieces of three letters: "lamp" contains "lam" and "amp" (and pieces for the start and
end of words). A GIN index stores which rows contain each piece, like the index at the back of a book. PostgreSQL looks up the
pieces, and then checks the few rows it found.

- The three columns are combined with OR, so each one needs its index. If one were missing, the whole table would be read again.
- The index is on `UPPER(name)`, because that is what the query asks for. A test checks that the two still fit together.
- A search of one or two letters has no complete piece, so it still reads the table.
- For "lamp" the list query uses `product_created` instead: many products match, so walking from the newest finds 20 quickly. The count
  uses the search indexes. PostgreSQL chooses the cheaper way each time.

| Index | Size at 5,000 products |
|---|---|
| `product_created`, `product_price` | 176 KB each |
| `product_name` | 344 KB |
| `product_name_search` | 416 KB |
| `product_sku_search` | 208 KB |
| `product_description_search` | 616 KB |

**The price:** all of them have to be updated when a product is added or edited. Products are read far more often than they are changed.

## Pagination: offset or cursor

**Offset** (`?page=250`) means "skip 4,980 rows, then give me 20". The database really has to walk past the skipped rows, so every page
is slower than the one before. If a product is added while somebody is browsing, rows move, and one can appear twice or be missed.

**Cursor** (also called keyset) means "give me the 20 rows after this price and id". The index jumps straight to that place, so every page
is equally fast, and new rows do not move the others. But there are no page numbers, no total and no jump to page 7, only
"next" and "previous".

Measured with 100,000 products, sorted by price:

| Rows skipped | Offset | Cursor |
|---|---|---|
| 0 | 0.6 ms | 0.6 ms |
| 1,000 | 12.9 ms | 0.6 ms |
| 20,000 | 158.5 ms | 0.4 ms |
| 99,000 | 489.5 ms | 0.2 ms |

**Chosen: offset.** The shop shows the total and page numbers, and several sort orders. People look at the first pages, and even the last
page of 5,000 products takes about 20 ms. One pagination style for the whole API is also simpler for clients.

**When I would change:** with about 100,000 products, or for an endless-scroll feed or a data export to another system. The total is then the first
problem: counting took 147 ms at that size, on every page. DRF has `CursorPagination`, which fits the same indexes.
The CSV export already avoids the problem, because it reads one long query instead of pages (D25).

## Indexes not added

- **Category.** The foreign key already has one. PostgreSQL did not use it in any of these queries, because with 11 subcategories walking
  the sort index and skipping is cheaper.
- **`is_active`.** Nearly every product is active, so an index on it would not exclude anything.

## Query plans

These come from a second run with all the indexes removed and then present, so the times differ a little from the table above.

### The first page

Before: everything is read and joined, and then sorted.
```
Limit (actual time=46.955..46.965 rows=20 loops=1)
  ->  Sort (actual time=46.953..46.959 rows=20 loops=1)
        Sort Key: catalog_product.created_at DESC, catalog_product.id DESC
        Sort Method: top-N heapsort  Memory: 44kB
        ->  Hash Left Join (actual time=2.493..42.263 rows=5000 loops=1)
              ->  Hash Left Join (actual time=0.052..25.811 rows=5000 loops=1)
                    ->  Hash Join (actual time=0.037..12.403 rows=5000 loops=1)
                          ->  Seq Scan on catalog_product (actual time=0.011..2.114 rows=5000 loops=1)
                          ->  Seq Scan on catalog_category (actual time=0.005..0.010 rows=15 loops=1)
                    ->  Seq Scan on catalog_category t3 (actual time=0.002..0.006 rows=15 loops=1)
              ->  Seq Scan on inventory_inventoryitem (actual time=0.005..1.173 rows=5000 loops=1)
Execution Time: 47.026 ms
```
After: 20 products from the index, and 20 lookups for their stock.
```
Limit (actual time=0.096..0.288 rows=20 loops=1)
  ->  Nested Loop Left Join (actual time=0.095..0.282 rows=20 loops=1)
        ->  Nested Loop Left Join (actual time=0.084..0.191 rows=20 loops=1)
              ->  Nested Loop (actual time=0.060..0.132 rows=20 loops=1)
                    ->  Index Scan Backward using product_created on catalog_product (actual time=0.042..0.054 rows=20 loops=1)
                    ->  Index Scan using catalog_category_pkey on catalog_category (actual time=0.003..0.003 rows=1 loops=10)
              ->  Seq Scan on catalog_category t3 (actual time=0.012..0.016 rows=13 loops=1)
        ->  Index Scan using inventory_inventoryitem_product_id_key on inventory_inventoryitem (actual time=0.003..0.003 rows=1 loops=20)
Execution Time: 0.386 ms
```

### Sorted by price

Before: the same full scan and sort as above (24.193 ms). After:
```
Limit (actual time=0.430..0.436 rows=20 loops=1)
  ->  Incremental Sort (actual time=0.428..0.432 rows=20 loops=1)
        Sort Key: catalog_product.price, catalog_product.id DESC
        Presorted Key: catalog_product.price
        ->  Nested Loop Left Join (actual time=0.065..0.376 rows=22 loops=1)
              ...
                          ->  Index Scan using product_price on catalog_product (actual time=0.019..0.056 rows=22 loops=1)
Execution Time: 0.518 ms
```
`ordering=name` gives the same kind of plan with `product_name`.

### A price range

Before:
```
->  Seq Scan on catalog_product (actual time=0.042..10.060 rows=49 loops=1)
      Filter: (is_active AND (price >= '500') AND (price <= '600'))
      Rows Removed by Filter: 4951
Execution Time: 12.022 ms
```
After:
```
->  Bitmap Heap Scan on catalog_product (actual time=0.024..0.071 rows=49 loops=1)
      ->  Bitmap Index Scan on product_price (actual time=0.015..0.015 rows=49 loops=1)
            Index Cond: ((price >= '500') AND (price <= '600'))
Execution Time: 1.587 ms
```

### Counting the matches of "lamp"

Before:
```
->  Seq Scan on catalog_product (actual time=0.102..22.043 rows=304 loops=1)
      Filter: (is_active AND ((upper(name) ~~ '%LAMP%') OR (upper(sku) ~~ '%LAMP%') OR (upper(description) ~~ '%LAMP%')))
      Rows Removed by Filter: 4696
Execution Time: 22.979 ms
```
After:
```
->  Bitmap Heap Scan on catalog_product (actual time=0.206..1.060 rows=304 loops=1)
      ->  BitmapOr (actual time=0.175..0.177 rows=0 loops=1)
            ->  Bitmap Index Scan on product_name_search (actual time=0.080..0.080 rows=304 loops=1)
            ->  Bitmap Index Scan on product_sku_search (actual time=0.009..0.009 rows=0 loops=1)
            ->  Bitmap Index Scan on product_description_search (actual time=0.086..0.086 rows=304 loops=1)
Execution Time: 1.693 ms
```
(`~~` is PostgreSQL's own name for LIKE.)

### The first image of 20 products

```
Unique (actual time=0.095..0.107 rows=20 loops=1)
  ->  Sort (actual time=0.094..0.098 rows=80 loops=1)
        Sort Key: product_id, "position", id
        ->  Bitmap Heap Scan on catalog_productimage (actual time=0.046..0.064 rows=80 loops=1)
              ->  Bitmap Index Scan on product_image_order (actual time=0.039..0.039 rows=80 loops=1)
Execution Time: 0.131 ms
```
