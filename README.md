# Shop — fixing a stock race condition in a DRF order endpoint

A small Django + Django REST Framework project on PostgreSQL that shows a classic **race condition** (overselling) and how to fix it at the database level.

## The problem

During a Friday sale a product had **5 items left, but 8 orders were placed**.

The order endpoint did two separate things:

1.  **read** the product and check `stock >= qty`
2.  **write** `stock = stock - qty`

With parallel requests, several workers read the same `stock = 5` before any of them saves, all pass the check, and all write back a value computed from the stale read. This is a *check-then-act* race with lost updates.

## What this project covers

Topic

Where

Postgres in Docker, config through `.env`

`docker-compose.yml`, `.env.example`, `Shop/Shop/settings.py`

Models `Product(name, stock)` and `Order(product, qty)`

`Shop/Products/models.py`, `Shop/Orders/models.py`

Naive (buggy) order endpoint, kept for the demo

`NaiveCreateOrderAPI` in `Shop/Orders/views.py`

Fixed order endpoint

`CreateOrderAPI` in `Shop/Orders/views.py`

Input validation (`qty >= 1`)

`Shop/Orders/serializers.py`

Reproducing the race with 20 parallel requests

`Shop/task_race.py` (`ThreadPoolExecutor` + `requests`)

Row locking: `transaction.atomic()` + `select_for_update()`

`Shop/Orders/views.py`

DB safety net: `CheckConstraint(stock >= 0)`

`Shop/Products/models.py`, `Shop/Products/migrations/0002_...py`

`409 Conflict` when there is not enough stock

`Shop/Orders/views.py`

### The naive version (before)

```python
product = Product.objects.get(pk=pk)   # read
if product.stock < qty:                # check
    return 409
product.stock -= qty                   # act on a possibly stale value
product.save()
```

### The fix (after)

```python
with transaction.atomic():
    product = Product.objects.select_for_update().get(pk=pk)  # SELECT ... FOR UPDATE
    if product.stock < qty:
        return Response({"detail": f"Not enough stock: requested {qty}, available {product.stock}"},
                        status=409)
    product.stock -= qty
    product.save(update_fields=["stock"])
    serializer.save()
```

-   `select_for_update()` takes a **row lock** on the product. A second transaction that wants the same row waits until the first one commits, and then reads the **updated** stock.
-   `transaction.atomic()` keeps the lock for the whole check → decrement → create order sequence. If anything fails, everything is rolled back (no order without a decrement).
-   `CheckConstraint(stock >= 0)` is the last line of defence: if some other code path ever produces a negative stock, PostgreSQL rejects it with an `IntegrityError`.

### Alternative approach (not implemented): conditional `UPDATE` with `F()`

```python
updated = Product.objects.filter(pk=pk, stock__gte=qty).update(stock=F("stock") - qty)
if updated == 0:
    return Response(..., status=409)
```

One atomic SQL statement (`UPDATE ... SET stock = stock - qty WHERE id = ? AND stock >= ?`), no lock held while Python code runs, so it scales better under heavy contention. The trade-off: you don't get the product object back, and complex business rules are harder to express in a single `WHERE`.

## Tech stack

-   Python 3.12+, Django 6.1, Django REST Framework 3.18
-   PostgreSQL 17 (Docker), psycopg 3
-   python-dotenv, requests

## Getting started

### 1. Clone and configure

```bash
git clone <repo-url> shop
cd shop
cp .env.example .env
```

Edit `.env`: set `POSTGRES_PASSWORD` and `SECRET_KEY`. Generate a key with:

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
source .venv/bin/activate          # Windows: .venvScriptsactivate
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

Method

URL

Body

Description

GET / POST

`/api/v1/productlist`

`{"name": "...", "stock": 5}`

list / create products

GET / PUT / PATCH / DELETE

`/api/v1/productdetail/<id>`

single product

POST

`/api/v1/createorders`

`{"product_id": 1, "qty": 1}`

create an order (fixed)

POST

`/api/v1/createorders-naive`

`{"product_id": 1, "qty": 1}`

create an order (buggy, demo only)

Order responses:

-   `201 Created` — order created, stock decreased
-   `400 Bad Request` — invalid body (unknown product, `qty < 1`)
-   `409 Conflict` — `{"detail": "Not enough stock: requested 1, available 0"}`

## Reproducing the race

With the server running (the dev server handles requests in parallel threads), from `Shop/`:

```bash
python task_race.py --naive   # before
python task_race.py           # after
```

By default the script creates a new product with `stock=5`, sends 20 parallel orders with `qty=1`, then reads the product back and prints the final stock. Options: `--product-id`, `--stock`, `--qty`, `--requests` (or env `PRODUCT_ID`, `BASE_URL`).

### Results

Before (naive endpoint):

```
endpoint:     createorders-naive
product_id:   6
stock before: 5
responses:    201x16, 409x4
201 / 409:    16 4
stock after:  0
sold 16 items, stock dropped by 5  <-- LOST UPDATES / OVERSELL
```

Over 3 more runs the naive endpoint returned 17, 18 and 11 successful orders out of 5 in stock.

After (fixed endpoint), the same on every run:

```
endpoint:     createorders
product_id:   7
stock before: 5
responses:    201x5, 409x15
201 / 409:    5 15
stock after:  0
sold 5 items, stock dropped by 5  OK
```

**Why the naive version never goes negative and never returns 500:** each request writes an absolute value computed from its own stale read (`stock = 5 - 1 = 4`), not a relative `stock - 1` in SQL. Because the check passed, that value is always `>= 0`, so `CheckConstraint` never fires. The bug shows up as **lost updates**: 16 orders were created, but the stock only went down by 5. The constraint would catch a version that decrements in SQL (`F("stock") - qty`) without a `WHERE stock >= qty` guard. That version would get `IntegrityError` → `500`.

## Project status

-    PostgreSQL in Docker, settings loaded from `.env`
-    `Product` / `Order` models and migrations
-    Naive endpoint and race reproduction (more than 5 × `201`)
-    Fix with `transaction.atomic()` + `select_for_update()` (5 × `201`, 15 × `409`, stock `0`)
-    `CheckConstraint(stock >= 0)`
-    `409 Conflict` with a clear message
-    `qty >= 1` validation

