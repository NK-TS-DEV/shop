"""
Fire N parallel orders at the order endpoint and report what happened.

    python task_race.py                    # fixed endpoint, new product with stock=5
    python task_race.py --naive            # buggy endpoint
    python task_race.py --product-id 3     # reuse an existing product
"""
import argparse
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000")


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--product-id", type=int, default=os.environ.get("PRODUCT_ID"),
                   help="existing product; if omitted a new one is created")
    p.add_argument("--stock", type=int, default=5, help="stock of the new product")
    p.add_argument("--qty", type=int, default=1, help="qty per order")
    p.add_argument("--requests", type=int, default=20, help="number of parallel requests")
    p.add_argument("--naive", action="store_true", help="hit the buggy endpoint")
    return p.parse_args()


def create_product(stock):
    r = requests.post(f"{BASE_URL}/api/v1/productlist",
                      json={"name": "Race test item", "stock": stock})
    r.raise_for_status()
    return r.json()["id"]


def get_stock(product_id):
    r = requests.get(f"{BASE_URL}/api/v1/productdetail/{product_id}")
    r.raise_for_status()
    return r.json()["stock"]


def main():
    args = parse_args()
    product_id = args.product_id or create_product(args.stock)
    stock_before = get_stock(product_id)

    path = "api/orders/naive/" if args.naive else "api/orders/"
    url = f"{BASE_URL}/{path}"

    def send_order(_):
        return requests.post(url, json={"product_id": product_id, "qty": args.qty}).status_code

    with ThreadPoolExecutor(max_workers=args.requests) as executor:
        codes = Counter(executor.map(send_order, range(args.requests)))

    stock_after = get_stock(product_id)
    ordered = codes[201] * args.qty

    print(f"endpoint:     {path}")
    print(f"product_id:   {product_id}")
    print(f"stock before: {stock_before}")
    print(f"responses:    " + ", ".join(f"{c}x{n}" for c, n in sorted(codes.items())))
    print(f"201 / 409:    {codes[201]} {codes[409]}")
    print(f"stock after:  {stock_after}")
    # Expected when all requests compete for the full stock: exactly stock_before // qty
    # orders succeed, the rest get 409, the stock ends at stock_before % qty, and the
    # stock went down by exactly what was sold.
    expected_ok = min(args.requests, stock_before // args.qty)
    passed = (
        codes[201] == expected_ok
        and codes[409] == args.requests - expected_ok
        and ordered == stock_before - stock_after
        and stock_after == stock_before - expected_ok * args.qty
    )
    print(f"sold {ordered} items, stock dropped by {stock_before - stock_after}")
    print("RESULT: OK" if passed else
          f"RESULT: FAIL (expected {expected_ok}x201, {args.requests - expected_ok}x409, "
          f"stock after {stock_before - expected_ok * args.qty})")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
