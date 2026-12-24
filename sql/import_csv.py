"""Reconcile Stage 4 orders. Only --import-orders permits normalization and inserts."""

import argparse
import csv
import hashlib
import io
import re
from datetime import datetime
from decimal import Decimal
from getpass import getpass
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "data" / "supply_chain_orders.csv"
BATCH = 1000
CSV_SHA256 = "4c392e71643497c96847140f9a0dab3f1199cf7ecbeeb8319aa4408734844f58"
REGION_FIXES = ("ORD-100458", "ORD-104802")
NULLABLE = {"Transportation Cost", "Delivery Date", "Customer Region"}
SCHEMA = {
    "Order ID": "varchar(16)",
    "Order Date": "datetime",
    "Product ID": "varchar(16)",
    "Product Category": "varchar(64)",
    "Supplier": "varchar(32)",
    "Warehouse": "varchar(32)",
    "Inventory Quantity": "int unsigned",
    "Reorder Level": "int unsigned",
    "Lead Time": "smallint unsigned",
    "Transportation Cost": "decimal(14,3)",
    "Delivery Date": "datetime",
    "Delivery Delay (Days)": "smallint unsigned",
    "Sales Quantity": "int unsigned",
    "Sales Revenue": "decimal(14,2)",
    "Customer Region": "varchar(64)",
    "Customer ID": "varchar(16)",
    "Order Status": "varchar(16)",
    "Purchase Cost": "decimal(14,2)",
    "Profit Margin": "decimal(6,4)",
}


def convert(name, value):
    kind = SCHEMA[name]
    if not value.strip():
        if name in NULLABLE:
            return None
        raise ValueError(f"Missing {name}")
    if kind.startswith("varchar"):
        if len(value) > int(kind[8:-1]):
            raise ValueError(f"Overlong {name}")
        return value
    if kind == "datetime":
        stamp = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        if stamp.year < 1000 or stamp.isoformat(" ") != value:
            raise ValueError(f"Invalid {name}")
        return stamp
    if kind.startswith("decimal"):
        precision, scale = map(int, kind[8:-1].split(","))
        if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value):
            raise ValueError(f"Invalid {name}")
        number = Decimal(value)
        if number.adjusted() >= precision - scale or number.as_tuple().exponent < -scale:
            raise ValueError(f"Out of precision or scale for {name}")
        return number
    limit = 65535 if kind == "smallint unsigned" else 4294967295
    if not re.fullmatch(r"[0-9]+", value) or int(value) > limit:
        raise ValueError(f"Invalid {name}")
    return int(value)


def read_orders():
    data = SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest() != CSV_SHA256:
        raise ValueError("CSV changed since Stage 4 preparation. Reconcile again.")
    rows = {}
    with io.StringIO(data.decode("utf-8-sig"), newline="") as file:
        reader = csv.reader(file, strict=True)
        if next(reader, None) != list(SCHEMA):
            raise ValueError("Unexpected CSV header or column order")
        for fields in reader:
            try:
                row = tuple(convert(k, v) for k, v in zip(SCHEMA, fields, strict=True))
                if row[0] in rows:
                    raise ValueError(f"Duplicate Order ID {row[0]}")
                rows[row[0]] = row
            except ValueError as exc:
                raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    if len(rows) != 9000:
        raise ValueError(f"Expected 9000 unique CSV orders, found {len(rows)}")
    return rows


def check_schema(cur):
    cur.execute("""
        SELECT c.COLUMN_NAME, c.COLUMN_TYPE, c.IS_NULLABLE, c.COLUMN_KEY, t.ENGINE
        FROM information_schema.COLUMNS c
        JOIN information_schema.TABLES t USING (TABLE_SCHEMA, TABLE_NAME)
        WHERE c.TABLE_SCHEMA = DATABASE() AND c.TABLE_NAME = 'supply_chain_orders'
        ORDER BY c.ORDINAL_POSITION
    """)
    expected = [(k, v, "YES" if k in NULLABLE else "NO",
                 "PRI" if k == "Order ID" else "", "InnoDB")
                for k, v in SCHEMA.items()]
    if cur.fetchall() != expected:
        raise ValueError("Missing table or schema mismatch with 01_database_setup.sql")


def fetch_orders(cur, *, lock):
    # A full locking scan in REPEATABLE READ protects rows and insertion gaps.
    sql = "SELECT * FROM supply_chain_orders"
    cur.execute(sql + (" FOR UPDATE" if lock else ""))
    records = cur.fetchall()
    indexed = {r[0]: r for r in records}
    if len(indexed) != len(records) or tuple(cur.column_names) != tuple(SCHEMA):
        raise ValueError("Duplicate database IDs or unexpected column layout")
    return indexed


def reconcile(source, existing):
    if len(existing) != 677 or not existing.keys() <= source.keys():
        raise ValueError("Expected exactly 677 existing IDs, all present in the CSV")
    region = list(SCHEMA).index("Customer Region")
    exact = 0
    for key, actual in existing.items():
        expected = source[key]
        if key in REGION_FIXES:
            if actual[region] != "" or expected[region] is not None:
                raise ValueError(f"Unexpected region state for {key}")
            expected = expected[:region] + ("",) + expected[region + 1:]
        else:
            exact += 1
        if actual != expected:
            raise ValueError(f"Unexpected database difference for {key}")
    missing = [row for key, row in source.items() if key not in existing]
    if exact != 675 or len(missing) != 8323 or not set(REGION_FIXES) <= existing.keys():
        raise ValueError("Stage 3.5 counts or normalization IDs changed")
    print("677 existing: 675 exact, 2 region fixes. Missing: 8323.")
    return missing


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--import-orders", action="store_true")
    args = parser.parse_args()
    rows = read_orders()
    print(f"Validated CSV rows: {len(rows)}")

    import mysql.connector

    db = mysql.connector.connect(
        host=args.host, port=args.port, user=args.user, password=getpass("MySQL password: "),
        database="supply_chain_db", autocommit=False, raise_on_warnings=True,
    )
    try:
        db.start_transaction(readonly=not args.import_orders, isolation_level="REPEATABLE READ")
        with db.cursor() as cur:
            # Access the target first so its metadata stays locked during validation.
            existing = fetch_orders(cur, lock=args.import_orders)
            check_schema(cur)
            missing = reconcile(rows, existing)
            if not args.import_orders:
                db.rollback()
                print("Read-only preflight passed. No rows inserted.")
                return
            cur.execute("""
                UPDATE supply_chain_orders SET `Customer Region` = NULL
                WHERE `Order ID` IN (%s, %s) AND OCTET_LENGTH(`Customer Region`) = 0
            """, REGION_FIXES)
            if cur.rowcount != 2:
                raise RuntimeError("Expected exactly two region corrections")
            columns = ", ".join(f"`{name}`" for name in SCHEMA)
            slots = ", ".join(["%s"] * len(SCHEMA))
            sql = f"INSERT INTO supply_chain_orders ({columns}) VALUES ({slots})"
            for i in range(0, len(missing), BATCH):
                batch = missing[i:i + BATCH]
                cur.executemany(sql, batch)
                if cur.rowcount != len(batch):
                    raise RuntimeError("Unexpected batch row count")
            if fetch_orders(cur, lock=True) != rows:
                raise RuntimeError("Final table does not match all 9000 converted CSV records")
    except BaseException as error:
        try:
            db.rollback()
        except BaseException as rollback_error:
            raise RuntimeError(
                f"Rollback could not be confirmed after {type(error).__name__}. "
                "Check the database before retrying."
            ) from rollback_error
        raise
    else:
        # A lost acknowledgement does not prove the server rejected COMMIT.
        try:
            db.commit()
        except BaseException as error:
            raise RuntimeError(
                "Commit outcome unknown. Reconcile the table before retrying."
            ) from error
    finally:
        db.close()
    print(f"Committed 2 region corrections and {len(missing)} inserts. Verified {len(rows)} orders.")


if __name__ == "__main__":
    main()
