"""Build data/demo.db: a small SQLite database with the same table shapes as
AdventureWorksLT's SalesLT schema (ProductCategory, Product, Customer,
SalesOrderHeader, SalesOrderDetail). Deterministic, so evals are repeatable.

    python scripts/make_demo_db.py
"""
from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "demo.db"

SCHEMA = """
CREATE TABLE ProductCategory (
    ProductCategoryID       INTEGER PRIMARY KEY,
    ParentProductCategoryID INTEGER REFERENCES ProductCategory(ProductCategoryID),
    Name                    TEXT NOT NULL
);
CREATE TABLE Product (
    ProductID         INTEGER PRIMARY KEY,
    Name              TEXT NOT NULL,
    ProductNumber     TEXT NOT NULL,
    Color             TEXT,
    StandardCost      NUMERIC NOT NULL,
    ListPrice         NUMERIC NOT NULL,
    ProductCategoryID INTEGER NOT NULL REFERENCES ProductCategory(ProductCategoryID),
    SellStartDate     DATE NOT NULL,
    SellEndDate       DATE
);
CREATE TABLE Customer (
    CustomerID   INTEGER PRIMARY KEY,
    FirstName    TEXT NOT NULL,
    LastName     TEXT NOT NULL,
    CompanyName  TEXT,
    EmailAddress TEXT,
    CountryRegion TEXT NOT NULL
);
CREATE TABLE SalesOrderHeader (
    SalesOrderID INTEGER PRIMARY KEY,
    OrderDate    DATE NOT NULL,
    CustomerID   INTEGER NOT NULL REFERENCES Customer(CustomerID),
    Status       INTEGER NOT NULL,          -- 5 = shipped, 6 = cancelled
    ShipMethod   TEXT NOT NULL,
    SubTotal     NUMERIC NOT NULL,
    TaxAmt       NUMERIC NOT NULL,
    Freight      NUMERIC NOT NULL,
    TotalDue     NUMERIC NOT NULL
);
CREATE TABLE SalesOrderDetail (
    SalesOrderDetailID INTEGER PRIMARY KEY,
    SalesOrderID       INTEGER NOT NULL REFERENCES SalesOrderHeader(SalesOrderID),
    ProductID          INTEGER NOT NULL REFERENCES Product(ProductID),
    OrderQty           INTEGER NOT NULL,
    UnitPrice          NUMERIC NOT NULL,
    UnitPriceDiscount  NUMERIC NOT NULL,
    LineTotal          NUMERIC NOT NULL
);
"""

PARENTS = {1: "Bikes", 2: "Components", 3: "Clothing", 4: "Accessories"}
CHILDREN = [
    (5, 1, "Mountain Bikes"), (6, 1, "Road Bikes"), (7, 1, "Touring Bikes"),
    (8, 2, "Handlebars"), (9, 2, "Wheels"), (10, 2, "Brakes"),
    (11, 3, "Jerseys"), (12, 3, "Gloves"), (13, 3, "Shorts"),
    (14, 4, "Helmets"), (15, 4, "Bottles and Cages"), (16, 4, "Lights"),
]
PRICE_BANDS = {
    5: (900, 3400), 6: (700, 3600), 7: (750, 2400), 8: (40, 120), 9: (60, 1100), 10: (60, 110),
    11: (45, 55), 12: (20, 40), 13: (55, 75), 14: (30, 60), 15: (5, 12), 16: (25, 70),
}
COLORS = ["Black", "Red", "Silver", "Blue", "Yellow", None]
FIRST = ["Aisha", "Omar", "Priya", "Rahul", "Sara", "James", "Mei", "Lucas", "Fatima", "Arjun",
         "Elena", "Noah", "Layla", "Kenji", "Zara"]
LAST = ["Khan", "Patel", "Smith", "Garcia", "Chen", "Ali", "Reddy", "Müller", "Silva", "Haddad"]
COMPANIES = ["Desert Cycles", "Peak Riders", "Harbor Bikes", "Urban Pedal Co", "Summit Sports",
             "Coastal Gear", "Trail Masters", "Metro Wheels", "Falcon Outfitters", "Oasis Bike Shop"]
COUNTRIES = ["Qatar", "United Arab Emirates", "India", "United Kingdom", "United States"]
SHIP = ["CARGO TRANSPORT 5", "OVERNIGHT J-FAST", "ZY - EXPRESS"]


def build(path: Path = DB, seed: int = 42) -> Path:
    rnd = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)

    con.executemany("INSERT INTO ProductCategory VALUES (?, NULL, ?)", list(PARENTS.items()))
    con.executemany("INSERT INTO ProductCategory VALUES (?, ?, ?)", CHILDREN)

    products = []
    pid = 700
    for cat_id, _, cat_name in CHILDREN:
        lo, hi = PRICE_BANDS[cat_id]
        for i in range(3):
            pid += 1
            price = round(rnd.uniform(lo, hi), 2)
            cost = round(price * rnd.uniform(0.45, 0.65), 2)
            name = f"{cat_name.rstrip('s')} {['Sport', 'Pro', 'Elite'][i]}"
            start = date(2024, 1, 1) + timedelta(days=rnd.randint(0, 200))
            end = date(2026, 6, 30) if (cat_id == 7 and i == 0) else None
            products.append((pid, name, f"{cat_name[:2].upper()}-{pid}", rnd.choice(COLORS),
                             cost, price, cat_id, start.isoformat(), end.isoformat() if end else None))
    con.executemany("INSERT INTO Product VALUES (?,?,?,?,?,?,?,?,?)", products)

    customers = []
    for cid in range(1, 31):
        fn, ln = rnd.choice(FIRST), rnd.choice(LAST)
        company = COMPANIES[(cid - 1) % len(COMPANIES)]
        customers.append((cid, fn, ln, company, f"{fn.lower()}.{ln.lower()}@example.com",
                          COUNTRIES[cid % len(COUNTRIES)]))
    con.executemany("INSERT INTO Customer VALUES (?,?,?,?,?,?)", customers)

    detail_id = 1
    start = date(2025, 1, 1)
    for oid in range(71001, 71161):
        order_date = start + timedelta(days=rnd.randint(0, 690))
        cust = rnd.randint(1, 30)
        status = 6 if rnd.random() < 0.08 else 5
        lines = rnd.sample(products, rnd.randint(1, 4))
        subtotal = 0.0
        for p in lines:
            qty = rnd.randint(1, 6)
            disc = rnd.choice([0, 0, 0, 0.02, 0.05, 0.1])
            unit = p[5]
            line_total = round(qty * unit * (1 - disc), 2)
            subtotal += line_total
            con.execute("INSERT INTO SalesOrderDetail VALUES (?,?,?,?,?,?,?)",
                        (detail_id, oid, p[0], qty, unit, disc, line_total))
            detail_id += 1
        subtotal = round(subtotal, 2)
        tax = round(subtotal * 0.08, 2)
        freight = round(subtotal * 0.025, 2)
        con.execute("INSERT INTO SalesOrderHeader VALUES (?,?,?,?,?,?,?,?,?)",
                    (oid, order_date.isoformat(), cust, status, rnd.choice(SHIP),
                     subtotal, tax, freight, round(subtotal + tax + freight, 2)))
    con.commit()
    con.close()
    return path


if __name__ == "__main__":
    print(f"Wrote {build()}")
