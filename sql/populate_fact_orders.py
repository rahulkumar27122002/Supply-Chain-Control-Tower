"""Stage 5: preview by default. Use --populate-fact-orders only after approval."""

import argparse
import csv
import hashlib
import io
import re
import sys
import warnings
from datetime import date
from getpass import GetPassWarning, getpass
from pathlib import Path

import mysql.connector
import import_csv as raw


SQL_DIR = Path(__file__).resolve().parent
DATA = SQL_DIR.parent / "data" / "powerbi"
FACT_HASH = "bbcc3bb53ded7ed2db46edc86e2bfdba32530ba420dc025ea97d8fb748b96175"
SQL_HASH = "7c0620bd49e0b035592ec0fe0aabf9d708f940c75b45a40b8cc494127b53382d"
RAW = "supply_chain_orders"
FACT = "fact_orders"
FLAGS = {"Is On-Time": "tinyint(1)", "Is Stockout Risk": "tinyint(1)"}
DIMS = {
    "dim_product": {"Product ID": "varchar(16)", "Product Category": "varchar(64)",
                    "Reorder Level": "int unsigned"},
    "dim_supplier": {"Supplier": "varchar(32)"},
    "dim_warehouse": {"Warehouse": "varchar(32)"},
    "dim_date": {"Date": "date", "Year": "smallint unsigned", "Month": "tinyint unsigned",
                 "MonthName": "char(3)", "Quarter": "tinyint unsigned", "YearMonth": "char(7)"},
}
SCHEMAS = {RAW: raw.SCHEMA, **DIMS, FACT: {**raw.SCHEMA, **FLAGS}}
EXPECTED = {FACT: 9000, "dim_product": 60, "dim_supplier": 17,
            "dim_warehouse": 5, "dim_date": 1127}
FOREIGN_KEYS = {(next(iter(DIMS[t])), "supply_chain_db", t, next(iter(DIMS[t])))
                for t in ("dim_product", "dim_supplier", "dim_warehouse")}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def typed(name, value):
    if name in FLAGS:
        return {"True": 1, "False": 0}[value]
    if name in raw.SCHEMA:
        return raw.convert(name, value)
    if name == "Date":
        return date.fromisoformat(value)
    return int(value) if name in ("Year", "Month", "Quarter") else value


def reference(table):
    data = (DATA / f"{table}.csv").read_bytes()
    if table == FACT:
        require(hashlib.sha256(data).hexdigest() == FACT_HASH, "Fact CSV checksum changed")
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    names = list(SCHEMAS[table])
    require(next(reader, None) == names, f"{table}: unexpected header")
    rows = {}
    for fields in reader:
        row = tuple(typed(k, v) for k, v in zip(names, fields, strict=True))
        require(row[0] not in rows, f"{table}: duplicate key")
        rows[row[0]] = row
    require(len(rows) == EXPECTED[table], f"{table}: unexpected row count")
    return rows


def validate_metrics(refs):
    orders, facts = refs[RAW], refs[FACT]
    require(orders.keys() == facts.keys(), "Raw and fact IDs differ")
    costs = dates = cancelled = regions = on_time = risk = 0
    for key, row in facts.items():
        f = dict(zip(SCHEMAS[FACT], row, strict=True))
        s = dict(zip(raw.SCHEMA, orders[key], strict=True))
        for column, _, table, _ in FOREIGN_KEYS:
            require(f[column] == s[column] and f[column] in refs[table],
                    f"{key}: unresolved or changed {column}")
        require(refs["dim_product"][f["Product ID"]][1:] ==
                (f["Product Category"], f["Reorder Level"]), f"{key}: product mismatch")
        is_cancelled = s["Order Status"] == "Cancelled"
        require((f["Delivery Date"] is None) == is_cancelled, f"{key}: delivery mismatch")
        require(f["Transportation Cost"] is not None and f["Customer Region"] is not None,
                f"{key}: unresolved cost or region")
        for stamp in (f["Order Date"], f["Delivery Date"]):
            if stamp is not None:
                require(stamp.date() in refs["dim_date"], f"{key}: date outside calendar")
        cancelled += is_cancelled
        costs += not is_cancelled and s["Transportation Cost"] is None
        dates += not is_cancelled and s["Delivery Date"] is None
        regions += s["Customer Region"] is None
        on_time += f["Is On-Time"]
        risk += f["Is Stockout Risk"]
    require((costs, dates, cancelled, regions, on_time, risk) == (148, 87, 263, 49, 4934, 1379),
            "Unexpected transformation totals")
    print("Reference: 148 costs, 87 dates, 263 NULL deliveries, 49 regions, "
          "4934 on-time, 1379 at risk. No unresolved keys.")


def query(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchall()


def compare(cur, table, sql, expected):
    records = query(cur, sql)
    require(tuple(cur.column_names) == tuple(SCHEMAS[table]), f"{table}: column mismatch")
    actual = {row[0]: row for row in records}
    require(len(actual) == len(records) and actual.keys() == expected.keys(),
            f"{table}: duplicate, missing or unexpected keys")
    for key, row in actual.items():
        if row != expected[key]:
            changed = [c for c, a, b in zip(SCHEMAS[table], row, expected[key], strict=True)
                       if a != b]
            raise ValueError(f"{table}: {key} differs in {changed}")


def check_trigger_visibility(cur):
    # Expand only enabled roles. Unsupported role identities or grant lookup
    # errors must stop the transaction before reading potentially filtered metadata.
    roles = query(cur, "SELECT ROLE_NAME, ROLE_HOST FROM information_schema.ENABLED_ROLES")
    identities = []
    for name, host in roles:
        require(all(isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_.:%-]+", v)
                    for v in (name, host)), "Cannot safely resolve active role identity")
        identities.append(f"`{name}`@`{host}`")
    statement = "SHOW GRANTS FOR CURRENT_USER"
    if identities:
        statement += " USING " + ", ".join(identities)
    grants = query(cur, statement)
    # A schema restriction can override a global grant. Refuse ambiguous
    # privilege sets rather than trying to reproduce server privilege precedence.
    visible = False
    for (grant,) in grants:
        line = grant.strip()
        require(line.startswith("GRANT "), "Partial revoke or unknown grant format")
        privileges, separator, target = line[6:].partition(" ON ")
        if not separator:
            continue  # Role assignment, not a privilege grant.
        scope, to, _ = target.partition(" TO ")
        if not to or scope not in ("*.*", "`supply_chain_db`.*",
                                  "`supply_chain_db`.`fact_orders`",
                                  "supply_chain_db.*", "supply_chain_db.fact_orders"):
            continue
        if re.fullmatch(r"[A-Z0-9_ ,]+", privileges):
            visible |= any(p.strip() in ("TRIGGER", "ALL PRIVILEGES")
                           for p in privileges.split(","))
    require(visible, "Cannot verify effective TRIGGER privilege on fact_orders")


def check_metadata(cur):
    require(query(cur, "SELECT @@SESSION.foreign_key_checks") == [(1,)], "FK checks disabled")
    # The expression overrides the column default; the source must support it.
    require(query(cur, """
        SELECT c.CHARACTER_SET_NAME, b.COLLATION_NAME, b.PAD_ATTRIBUTE
        FROM information_schema.COLUMNS c
        JOIN information_schema.COLLATIONS b ON b.CHARACTER_SET_NAME = c.CHARACTER_SET_NAME
        WHERE c.TABLE_SCHEMA = DATABASE() AND c.TABLE_NAME = 'supply_chain_orders'
          AND c.COLUMN_NAME = 'Customer Region' AND b.COLLATION_NAME = 'utf8mb4_0900_bin'
    """) == [("utf8mb4", "utf8mb4_0900_bin", "NO PAD")],
            "Customer Region requires utf8mb4 with utf8mb4_0900_bin available")
    for table, schema in SCHEMAS.items():
        nullable = raw.NULLABLE if table == RAW else ({"Delivery Date"} if table == FACT else set())
        columns = query(cur, """
            SELECT c.COLUMN_NAME, c.COLUMN_TYPE, c.IS_NULLABLE, c.COLUMN_KEY = 'PRI', t.ENGINE
            FROM information_schema.COLUMNS c
            JOIN information_schema.TABLES t USING (TABLE_SCHEMA, TABLE_NAME)
            WHERE c.TABLE_SCHEMA = DATABASE() AND c.TABLE_NAME = %s
            ORDER BY c.ORDINAL_POSITION
        """, (table,))
        expected = [(name, kind, "YES" if name in nullable else "NO", i == 0, "InnoDB")
                    for i, (name, kind) in enumerate(schema.items())]
        require(columns == expected, f"{table}: schema, primary key or engine changed")
    keys = query(cur, """
        SELECT COLUMN_NAME, REFERENCED_TABLE_SCHEMA, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME
        FROM information_schema.KEY_COLUMN_USAGE
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'fact_orders'
          AND REFERENCED_TABLE_NAME IS NOT NULL
    """)
    require(len(keys) == 3 and set(keys) == FOREIGN_KEYS, "Fact foreign keys changed")
    check_trigger_visibility(cur)
    require(not query(cur, """
        SELECT TRIGGER_NAME FROM information_schema.TRIGGERS
        WHERE TRIGGER_SCHEMA = DATABASE() AND EVENT_OBJECT_TABLE = 'fact_orders'
    """), "Unexpected fact trigger")


def run_checks(cur, refs, projection, write):
    # Under REPEATABLE READ, full locking scans also protect insertion gaps.
    share = " FOR SHARE" if write else ""
    for table in (RAW, *DIMS):
        compare(cur, table, f"SELECT * FROM `{table}`" + share, refs[table])
    exclusive = " FOR UPDATE" if write else ""
    require(not query(cur, "SELECT `Order ID` FROM fact_orders" + exclusive),
            "fact_orders is not empty")
    check_metadata(cur)
    compare(cur, FACT, projection, refs[FACT])
    print("Projection verified: 9000 unique IDs, 21 columns, 189000 matching values.")
    if write:
        columns = ", ".join(f"`{name}`" for name in SCHEMAS[FACT])
        cur.execute(f"INSERT INTO fact_orders ({columns})\n{projection}")
        require(cur.rowcount == 9000, "Unexpected insert count")
        compare(cur, FACT, "SELECT * FROM fact_orders FOR UPDATE", refs[FACT])
        print("Stored rows verified before commit: 9000 unique IDs, 189000 matching values.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--user", required=True)
    parser.add_argument("--populate-fact-orders", action="store_true")
    args = parser.parse_args()
    write = args.populate_fact_orders
    # read_orders verifies the Stage 4 raw file hash, header and 9000 unique IDs.
    refs = {RAW: raw.read_orders(), **{t: reference(t) for t in EXPECTED}}
    validate_metrics(refs)
    data = (SQL_DIR / "02_populate_fact_orders.sql").read_bytes()
    require(hashlib.sha256(data).hexdigest() == SQL_HASH, "Fact SQL checksum changed")
    text = data.decode("utf-8")
    projection = "\n".join(line for line in text.splitlines()
                           if not line.strip().startswith("--")).strip().removesuffix(";")
    require(projection.startswith("WITH ") and ";" not in projection,
            "Expected a single fact projection")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        password = getpass("MySQL password: ")
    db = mysql.connector.connect(host=args.host, port=args.port, user=args.user,
                                 password=password, database="supply_chain_db",
                                 autocommit=False, raise_on_warnings=True)
    del password
    try:
        db.start_transaction(readonly=not write, isolation_level="REPEATABLE READ")
        with db.cursor() as cur:
            run_checks(cur, refs, projection, write)
    except BaseException:
        try:
            db.rollback()
        except BaseException:
            print("Rollback unconfirmed. Reconcile before retrying.", file=sys.stderr)
            raise
        print("Transaction rolled back.", file=sys.stderr)
        raise
    else:
        if write:
            try:
                db.commit()
            except BaseException:
                print("COMMIT outcome uncertain. Do not retry. Reconcile read-only first.",
                      file=sys.stderr)
                raise
            print("COMMITTED: 9000 fact orders.")
        else:
            db.rollback()
            print("Read-only preview rolled back. No data written.")
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except mysql.connector.Error as error:
        sys.exit(f"MySQL error {error.errno} (SQLSTATE {error.sqlstate}).")
    except (ValueError, OSError, csv.Error) as error:
        sys.exit(str(error))
