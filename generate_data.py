"""Generates 30 days of messy daily CSV feeds with known, injected faults.
Run:  python generate_data.py   ->  data/feeds/*.csv  +  data/answer_key.csv
"""
import os
from datetime import date, timedelta
import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
START, DAYS = date(2026, 11, 1), 30
OUT = "data/feeds"
os.makedirs(OUT, exist_ok=True)

FIRST = ["Aarav", "Vedant", "Isha", "Sneha", "Rohan", "Priya", "Kunal", "Neha", "Amit", "Pooja", "Siddharth", "Anjali"]
LAST = ["Patil", "Deshmukh", "Joshi", "Kulkarni", "Shah", "Mehta", "Pawar", "More", "Jadhav", "Iyer"]
CITIES = ["Pune", "Mumbai", "Nagpur", "Nashik", "Aurangabad", "Kolhapur"]
METHODS = ["UPI", "Card", "COD", "NetBanking"]
key = []


def log(day_no, feed, fault, detail):
    key.append({"day_no": day_no, "date": START + timedelta(days=day_no - 1),
                "feed": feed, "fault": fault, "detail": detail})


def make_orders(day, n):
    return pd.DataFrame({
        "order_id": [f"ORD{day:%m%d}{i:04d}" for i in range(n)],
        "customer_id": rng.integers(1, 3001, n),
        "order_date": day,
        "amount": (rng.gamma(2, 600, n) + 50).round(2),
        "status": rng.choice(["placed", "shipped", "returned"], n, p=[.2, .7, .1]),
    })


def make_customers(d, day, n=100):
    ids = np.arange(d * n + 1, d * n + n + 1)
    first = rng.choice(FIRST, n)
    last = rng.choice(LAST, n)
    return pd.DataFrame({
        "customer_id": ids,
        "name": [f"{f} {l}" for f, l in zip(first, last)],
        "email": [f"{f.lower()}.{l.lower()}{i}@mail.com" for f, l, i in zip(first, last, ids)],
        "city": rng.choice(CITIES, n),
        "signup_date": day,
    })


def make_payments(orders, day):
    paid = orders.sample(frac=0.96, random_state=int(day.strftime("%m%d")))
    return pd.DataFrame({
        "payment_id": [f"PAY{day:%m%d}{i:04d}" for i in range(len(paid))],
        "order_id": paid["order_id"].values,
        "method": rng.choice(METHODS, len(paid)),
        "amount": paid["amount"].values,
        "paid_at": [f"{day} {rng.integers(8, 23):02d}:{rng.integers(0, 60):02d}:00" for _ in range(len(paid))],
    })


for d in range(DAYS):
    n, day = d + 1, START + timedelta(days=d)
    orders = make_orders(day, 150 if n == 18 else int(rng.integers(470, 531)))
    cust = make_customers(d, day)
    pay = make_payments(orders, day)

    if n == 12:
        cust.loc[cust.sample(frac=.15, random_state=1).index, "email"] = None
        log(n, "customers", "null_spike", "15% of email values set to NULL")
    if n == 15:
        orders = pd.concat([orders, orders.sample(30, random_state=2)], ignore_index=True)
        log(n, "orders", "duplicates", "30 duplicated order_id rows")
    if n == 18:
        pay = make_payments(orders, day)
        log(n, "orders", "volume_drop", "only 150 rows instead of ~500")
        log(n, "payments", "volume_drop", "only ~144 rows instead of ~480")
    if n == 20:
        orders = orders.rename(columns={"amount": "amt"})
        log(n, "orders", "schema_drift", "column 'amount' renamed to 'amt'")
    if n == 23:
        orders.loc[orders.sample(5, random_state=3).index, "amount"] = 9999999
        log(n, "orders", "outliers", "5 amounts set to 9,999,999")
    if n == 26:
        idx = pay.sample(20, random_state=4).index
        pay.loc[idx, "order_id"] = [f"ORD9999{i:04d}" for i in range(20)]
        log(n, "payments", "referential_break", "20 payments point to non-existent order_id")

    cust.to_csv(f"{OUT}/customers_{day}.csv", index=False)
    if n == 7:
        log(n, "orders", "missing_file", "orders feed not delivered")
        log(n, "payments", "missing_file", "payments feed not delivered")
        continue
    orders.to_csv(f"{OUT}/orders_{day}.csv", index=False)
    pay.to_csv(f"{OUT}/payments_{day}.csv", index=False)

pd.DataFrame(key).sort_values("day_no").to_csv("data/answer_key.csv", index=False)
print(f"Done: {len(os.listdir(OUT))} feed files, {len(key)} injected faults -> data/answer_key.csv")
