from concurrent.futures import ThreadPoolExecutor
import requests


URL = "http://127.0.0.1:8000/api/v1/createorders"


def send_order(_):
    response = requests.post(URL, json={"product_id": 5, "qty": 1000})
    return response.status_code


with ThreadPoolExecutor(max_workers=20) as executor:
    results = list(executor.map(send_order, range(20)))

print(results.count(201), results.count(409))