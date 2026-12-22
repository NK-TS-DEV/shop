# Shop — fixing a stock race condition in a DRF order endpoint

A small Django + Django REST Framework project on PostgreSQL that shows a classic **race condition** (overselling) and how to fix it at the database level.

## The problem

During a Friday sale a product had **5 items left, but 8 orders were placed** and the stock went negative.

The order endpoint did two separate things:

1.  **read** the product and check `stock >= qty`
2.  **write** `stock = stock - qty`

With parallel requests, several workers read the same `stock = 5` before any of them saves, all pass the check, and all subtract. This is a *check-then-act* (lost update) race.

## What this project covers

Topic

Where

Postgres in Docker, config through `.env`

`docker-compose.yml`, `.env.example`, `Shop/Shop/settings.py`

Models `Product(name, stock)` and `Order(product, qty)`

`Shop/Products/models.py`, `Shop/Orders/models.py`

DRF order endpoint

`Shop/Orders/views.py`, `Shop/Orders/serializers.py`

Reproducing the race with 20 parallel requests

`Shop/task_race.py` (`ThreadPoolExecutor` + `requests`)

Row locking: `transaction.atomic()` + `select_for_update()`

`Shop/Orders/views.py`

DB safety net: `CheckConstraint(stock >= 0)`

`Shop/Products/models.py` + migration `0002`

`409 Conflict` when there is not enough stock

`Shop/Orders/views.py`

### How the fix works

```python
with transaction.atomic():
    product = Product.objects.select_for_update().get(pk=product.pk)  # SELECT ... FOR UPDATE
    if product.stock < qty:
        return Response({"detail": "..."}, status=409)
    product.stock -= qty
    product.save()
    serializer.save()
```

-   `select_for_update()` takes a **row lock** on the product. A second transaction that wants the same row waits until the first one commits, and then reads the **updated** stock.
-   `transaction.atomic()` keeps the lock for the whole check → decrement → create order sequence. If anything fails, the whole thing is rolled back (no order without a decrement).
-   `CheckConstraint(stock >= 0)` is the last line of defence: even if some other code path forgets the lock, PostgreSQL rejects a negative stock with an `IntegrityError`.

### Alternative approach (not implemented): conditional `UPDATE` with `F()`

```python
updated = Product.objects.filter(pk=pk, stock__gte=qty).update(stock=F("stock") - qty)
if updated == 0:
    return Response(..., status=409)
```

One atomic SQL statement (`UPDATE ... SET stock = stock - qty WHERE id = ? AND stock >= ?`), no explicit lock held across Python code, so it scales better under heavy contention. The trade-off: you don't get the product object back and complex business rules are harder to express in a single `WHERE`.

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

create an order

Order responses:

-   `201 Created` — order created, stock decreased
-   `400 Bad Request` — invalid body (unknown product, bad qty)
-   `409 Conflict` — not enough stock

## Reproducing the race

1.  Create a product with `stock = 5`:
    
    ```bash
    curl -X POST http://127.0.0.1:8000/api/v1/productlist 
         -H "Content-Type: application/json" 
         -d '{"name": "Sale item", "stock": 5}'
    ```
    
2.  Put its `id` into `product_id` in `Shop/task_race.py` and set `qty` to `1`.
    
3.  With the server running (the dev server is multi-threaded), run:
    
    ```bash
    python Shop/task_race.py
    ```
    
    The script prints `<number of 201> <number of 409>`.
    

Expected result with the fix: **`5 15`** and the product's stock is exactly `0`. With the naive read-check-save version you would see more than 5 successful orders (and, without the constraint, a negative stock).

