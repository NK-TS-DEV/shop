# Shop — fixing a stock race condition in a DRF order endpoint

A small Django + Django REST Framework project on PostgreSQL that shows a classic **race condition** (overselling) and how to fix it at the database level.

## The problem

During a Friday sale a product had **5 items left, but 8 orders were placed**.

The order endpoint did two separate things:

1.  **read** the product and check `stock >= qty`
2.  **write** `stock = stock - qty`

With parallel requests, several workers read the same `stock = 5` before any of them saves, all pass the check, and all write back a value computed from the stale read. This is a *check-then-act* race with lost updates.

## What this project covers

| Topic | Where |
|---|---|
| Postgres in Docker, config through `.env` | `docker-compose.yml`, `.env.example`, `Shop/Shop/settings.py` |
| Models `Product(name, stock)` and `Order(product, qty)` | `Shop/Products/models.py`, `Shop/Orders/models.py` |
| Naive (buggy) order endpoint, kept for the demo | `NaiveCreateOrderAPI` in `Shop/Orders/views.py` |
| Fixed order endpoint | `CreateOrderAPI` in `Shop/Orders/views.py` |
| Input validation (`qty >= 1`, `stock >= 0`) | `Shop/Orders/serializers.py`, `Shop/Products/serializers.py` |
| Reproducing the race with 20 parallel requests | `Shop/task_race.py` (`ThreadPoolExecutor` + `requests`) |
| Row locking: `transaction.atomic()` + `select_for_update()` | `Shop/Orders/views.py` |
| DB safety net: `CheckConstraint(stock >= 0)` | `Shop/Products/models.py`, `Shop/Products/migrations/0002_alter_product_name_product_product_stock_gte_0.py` |
| `409 Conflict` when there is not enough stock | `Shop/Orders/views.py` |

### The naive version (before)

```python
product = get_object_or_404(Product, pk=pk)   # read
if product.stock < qty:                # check
    return 409
product.stock -= qty                   # act on a possibly stale value
product.save()
```

### The fix (after)

```python
with transaction.atomic():
    product = get_object_or_404(Product.objects.select_for_update(), pk=pk)  # SELECT ... FOR UPDATE
    if product.stock < qty:
        return Response({"detail": f"Not enough stock: requested {qty}, available {product.stock}"},
                        status=409)
    product.stock -= qty
    product.save(update_fields=["stock"])
    serializer.save()
```

- `select_for_update()` takes a **row lock** on the product. A second transaction that wants the same row waits until the first one commits, and then reads the **updated** stock.
- `transaction.atomic()` keeps the lock for the whole check → decrement → create order sequence. If anything fails, everything is rolled back (no order without a decrement).
- `CheckConstraint(stock >= 0)` is the last line of defence: if some other code path ever produces a negative stock, PostgreSQL rejects it with an `IntegrityError`.
  The API also validates `stock >= 0` in `ProductSerializer`, so bad input gets `400`, not `500`.
- `get_object_or_404` under the lock: if the product is deleted between validation and the lock,
  the client gets `404` instead of a `500` from `DoesNotExist`.

### Alternative approach (not implemented): conditional `UPDATE` with `F()`

```python
updated = Product.objects.filter(pk=pk, stock__gte=qty).update(stock=F("stock") - qty)
if updated == 0:
    return Response(..., status=409)
```

One atomic SQL statement (`UPDATE ... SET stock = stock - qty WHERE id = ? AND stock >= ?`), no lock held while Python code runs, so it scales better under heavy contention. The trade-off: you don't get the product object back, and complex business rules are harder to express in a single `WHERE`.

## Tech stack

- Python 3.12+, Django 6.1, Django REST Framework 3.18
- PostgreSQL 17 (Docker), psycopg 3
- python-dotenv, requests

## Getting started

### 1. Clone and configure

```bash
git clone <repo-url> shop
cd shop
cp .env.example .env
```

Edit `.env`: fill in `POSTGRES_PASSWORD` and `SECRET_KEY` (they are empty on purpose, Docker Compose and Django refuse to start without them). Generate a key with:

```bash
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
```

Keep `ALLOWED_HOSTS=localhost,127.0.0.1`, otherwise requests get `400 Bad Request` when `DEBUG=False`.

### 2. Start PostgreSQL

```bash
docker compose up -d
docker compose ps        # wait until the db is "healthy"
```

Postgres is exposed on `localhost:5435` (see `POSTGRES_PORT`).

### 3. Install dependencies

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 4. Migrate and run

```bash
cd Shop
python manage.py migrate
python manage.py createsuperuser   # optional, for /admin/
python manage.py runserver
```

## API

| Method | URL | Body | Description |
|---|---|---|---|
| GET / POST | `/api/v1/productlist` | `{"name": "...", "stock": 5}` | list / create products |
| GET / PUT / PATCH / DELETE | `/api/v1/productdetail/<id>` | | single product |
| POST | `/api/orders/` | `{"product_id": 1, "qty": 1}` | create an order (fixed) |
| POST | `/api/orders/naive/` | `{"product_id": 1, "qty": 1}` | create an order (buggy, demo only) |

Order responses:

- `201 Created` — order created, stock decreased
- `400 Bad Request` — invalid body (unknown product, `qty < 1`)
- `404 Not Found` — product deleted while the order was being processed
- `409 Conflict` — `{"detail": "Not enough stock: requested 1, available 0"}`

## Reproducing the race

With the server running (the dev server handles requests in parallel threads), from `Shop/`:

```bash
python task_race.py --naive   # before
python task_race.py           # after
```

By default the script creates a new product with `stock=5`, sends 20 parallel orders with `qty=1`, then reads the product back and prints the final stock.
It exits with code `0` only if exactly `stock // qty` orders succeeded, the rest got `409`
and the stock went down by exactly what was sold, so the fix can be checked automatically
(the naive endpoint exits with `1`). Options: `--product-id`, `--stock`, `--qty`, `--requests` (or env `PRODUCT_ID`, `BASE_URL`).

### Results

Verified on a fresh clone with an empty database (`git clone` → `cp .env.example .env` →
`migrate` → `runserver` → `task_race.py`). `migrate` creates the constraint in Postgres:

```
product_stock_gte_0 | CHECK ((stock >= 0))
```

Before (naive endpoint):

```
endpoint:     api/orders/naive/
product_id:   1
stock before: 5
responses:    201x18, 409x2
201 / 409:    18 2
stock after:  0
sold 18 items, stock dropped by 5
RESULT: FAIL (expected 5x201, 15x409, stock after 0)
exit code: 1
```

After (fixed endpoint):

```
endpoint:     api/orders/
product_id:   2
stock before: 5
responses:    201x5, 409x15
201 / 409:    5 15
stock after:  0
sold 5 items, stock dropped by 5
RESULT: OK
exit code: 0
```

Three more runs: naive gave 20, 18 and 20 successful orders; fixed gave `5 15` every time.
In the database every "fixed" product has `stock = 0` and exactly 5 orders.

**Why the naive version never goes negative and never returns 500:** each request writes an absolute value computed from its own stale read (`stock = 5 - 1 = 4`), not a relative `stock - 1` in SQL. Because the check passed, that value is always `>= 0`, so `CheckConstraint` never fires. The bug shows up as **lost updates**: 16 orders were created, but the stock only went down by 5. The constraint would catch a version that decrements in SQL (`F("stock") - qty`) without a `WHERE stock >= qty` guard. That version would get `IntegrityError` → `500`.

## Project status

- [x] PostgreSQL in Docker, settings loaded from `.env`
- [x] `Product` / `Order` models and migrations (committed, checked on a clean clone)
- [x] Naive endpoint and race reproduction (more than 5 × `201`)
- [x] Fix with `transaction.atomic()` + `select_for_update()` (5 × `201`, 15 × `409`, stock `0`)
- [x] `CheckConstraint(stock >= 0)` in the database
- [x] `409 Conflict` with a clear message
- [x] Validation: `qty >= 1` for orders, `stock >= 0` for products
- [x] `POST /api/orders/` as in the task
- [x] `task_race.py` exits non-zero when the result is wrong

To improve:

- [ ] Alternative fix with conditional `UPDATE` + `F()`
- [ ] Automated tests (`tests.py` files are empty)
