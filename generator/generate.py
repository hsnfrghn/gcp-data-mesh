"""Synthetic retail data generator (deterministic: same --seed => identical files).

Writes into --out (default data/landing/):
    products.csv, stores.csv
    orders/date=YYYY-MM-DD/events.jsonl      order events (placed / cancelled)
    inventory/date=YYYY-MM-DD/snapshot.csv   daily stock-on-hand snapshots

Bad data is injected ON PURPOSE so the pipeline and dbt tests have something to catch.
"""

import argparse
import csv
import json
import random
import shutil
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from faker import Faker

# --- Injection rates: teaching material, tweak them and watch the dead-letter counts move ---
CANCEL_RATE = 0.02  # share of events that are order_cancelled
MALFORMED_RATE = 0.01  # share of events broken on purpose
DUPLICATE_RATE = 0.005  # share of events written twice (same event_id)

N_PRODUCTS = 200
N_CUSTOMERS = 500
SKUS_PER_STORE = 60
EVENTS_PER_DAY = (300, 400)
# "# fmt: skip" below tells the formatter to leave this hand-aligned list alone.
CATEGORIES = [
    "Grocery", "Beverages", "Household", "Personal Care",
    "Electronics", "Toys", "Garden", "Stationery",
]  # fmt: skip
STORES = ["AMS-01", "RTM-01", "UTR-01", "DHG-01", "EIN-01", "WEB"]
MALFORMED_KINDS = ["missing_order_id", "bad_event_ts", "bad_qty"]


def make_products(rng: random.Random, fake: Faker) -> list[dict]:
    # A list comprehension: [expression for i in range(...)] builds one dict per SKU number.
    # f"{i:04d}" is an f-string with a format spec: pad the integer to 4 digits with zeros (7 -> 0007).
    # f"{x:.2f}" rounds a float to 2 decimals and returns text. "%" cycles through the categories.
    return [
        {
            "sku": f"SKU-{i:04d}",
            "name": f"{fake.word().title()} {fake.word().title()}",
            "category": CATEGORIES[i % len(CATEGORIES)],
            "unit_price": f"{rng.uniform(2.50, 120.00):.2f}",
        }
        for i in range(1, N_PRODUCTS + 1)
    ]


def _event_id(rng: random.Random) -> str:
    # uuid4() uses os.urandom (not reproducible); build a v4-shaped UUID from the seeded rng.
    # getrandbits(128) = a random 128-bit integer, which is exactly the size of a UUID.
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def _ts(day: date, rng: random.Random) -> str:
    # Midnight UTC of `day` plus a random number of seconds (86399 = 24*60*60 - 1).
    dt = datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(
        seconds=rng.randint(0, 86399)
    )
    # strftime = "string from time": %Y year, %m month, %d day, %H:%M:%S time; the trailing Z means UTC.
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _break(event: dict, rng: random.Random) -> str:
    """Corrupt `event` in place; return the kind of damage."""
    # Conditional expression: "A if condition else B". Cancel events have no lines, so no bad_qty.
    kinds = MALFORMED_KINDS if event["lines"] else ["missing_order_id", "bad_event_ts"]
    kind = rng.choice(kinds)
    if kind == "missing_order_id":
        del event["order_id"]
    elif kind == "bad_event_ts":
        event["event_ts"] = "2026-13-45T99:00:00Z"
    else:  # bad_qty
        event["lines"][0]["qty"] = rng.choice([0, -1])
    return kind


def make_order_events(
    day: date, rng: random.Random, products: list[dict], history: list[dict], next_order_no: int
) -> tuple[list[str], int, dict]:
    """Return (jsonl lines for the day, next_order_no, stats). `history` = valid earlier orders."""
    # `history` is a list we MUTATE (extend at the end) so the next day can cancel today's orders.
    stats = {"events": 0, "malformed": 0, "duplicates": 0, "cancelled": 0}
    events: list[dict] = []
    new_orders: list[dict] = []
    # `*EVENTS_PER_DAY` unpacks the tuple (300, 400) into two arguments: randint(300, 400).
    # `_` is the conventional name for a loop variable we never use.
    for _ in range(rng.randint(*EVENTS_PER_DAY)):
        # `history and ...`: an empty list is falsy, so nothing can be cancelled on day 1.
        # rng.random() returns a float in [0, 1), so "< 0.02" is true about 2% of the time.
        if history and rng.random() < CANCEL_RATE:
            original = rng.choice(history)  # always an order from an EARLIER day
            event = {
                "event_id": _event_id(rng),
                "event_type": "order_cancelled",
                "event_ts": _ts(day, rng),
                "order_id": original["order_id"],
                "customer_id": original["customer_id"],
                "store_id": original["store_id"],
                "currency": "EUR",
                "lines": [],
            }
            stats["cancelled"] += 1
        else:
            # 1 to 4 distinct products per order (sample = pick without repeats).
            lines = [
                {"sku": p["sku"], "qty": rng.randint(1, 5), "unit_price": float(p["unit_price"])}
                for p in rng.sample(products, rng.randint(1, 4))
            ]
            event = {
                "event_id": _event_id(rng),
                "event_type": "order_placed",
                "event_ts": _ts(day, rng),
                "order_id": f"O-{next_order_no:06d}",
                "customer_id": f"C-{rng.randint(1, N_CUSTOMERS):04d}",
                "store_id": rng.choice(STORES),
                "currency": "EUR",
                "lines": lines,
            }
            next_order_no += 1
            new_orders.append(event)
        if rng.random() < MALFORMED_RATE:
            _break(event, rng)
            stats["malformed"] += 1
            # Python compares dicts by value; the event may be a cancel, which is not in new_orders.
            if event in new_orders:
                new_orders.remove(event)  # a broken order can't be cancelled later
        events.append(event)
        if rng.random() < DUPLICATE_RATE:
            events.append(dict(event))  # dict(event) = a shallow copy; same event_id => duplicate
            stats["duplicates"] += 1
    # Sort by timestamp. `lambda e: ...` is a one-line function; .get(key, "") returns "" instead of
    # raising KeyError for events whose timestamp field is missing.
    events.sort(key=lambda e: e.get("event_ts", ""))
    history.extend(new_orders)
    stats["events"] = len(events)
    # json.dumps turns a dict into one JSON text line (JSONL = one JSON object per line).
    return [json.dumps(e) for e in events], next_order_no, stats


def generate(start: date, days: int, seed: int, out: Path) -> dict:
    rng = random.Random(seed)
    fake = Faker()
    fake.seed_instance(seed)

    # Regenerating must not leave stale partitions from an earlier, longer run.
    # `out / "orders"` works because pathlib.Path overloads "/" to join path segments.
    for sub in ("orders", "inventory"):
        shutil.rmtree(out / sub, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)

    products = make_products(rng, fake)
    # `with ... as f` closes the file automatically when the block ends (even on errors).
    # newline="" is what the csv module requires so it controls line endings itself.
    with (out / "products.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["sku", "name", "category", "unit_price"])
        w.writeheader()
        w.writerows(products)
    with (out / "stores.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["store_id", "store_type"])
        w.writerows([(s, "online" if s == "WEB" else "physical") for s in STORES])

    # Each store always stocks the same 60 SKUs; only the quantities change day to day.
    # Dict comprehension {key: value for ...}: store -> its fixed, sorted list of 60 SKUs.
    store_skus = {
        s: sorted(rng.sample([p["sku"] for p in products], SKUS_PER_STORE)) for s in STORES
    }
    # Nested loop in one expression; the dict key is a tuple (store, sku). The first `for` is outer.
    stock = {(s, sku): rng.randint(20, 200) for s in STORES for sku in store_skus[s]}

    totals = {"events": 0, "malformed": 0, "duplicates": 0, "cancelled": 0}
    history: list[dict] = []
    next_order_no = 1
    for d in range(days):
        day = start + timedelta(days=d)

        lines, next_order_no, stats = make_order_events(day, rng, products, history, next_order_no)
        for k, v in stats.items():  # .items() yields (key, value) pairs
            totals[k] += v
        orders_dir = out / "orders" / f"date={day.isoformat()}"
        orders_dir.mkdir(parents=True)  # parents=True also creates the missing "orders/" folder
        (orders_dir / "events.jsonl").write_text("\n".join(lines) + "\n")

        inv_dir = out / "inventory" / f"date={day.isoformat()}"
        inv_dir.mkdir(parents=True)
        with (inv_dir / "snapshot.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["snapshot_date", "store_id", "sku", "on_hand_qty"])
            # Tuple unpacking in the loop header: each item is ((store, sku), qty).
            for (store, sku), qty in stock.items():
                qty = max(0, qty - rng.randint(0, 8))  # sales draw stock down...
                if qty < 10:
                    qty += rng.randint(50, 150)  # ...and a delivery restocks it
                stock[(store, sku)] = qty
                w.writerow([day.isoformat(), store, sku, qty])
    return totals


def main() -> None:
    # argparse turns "--days 7" on the command line into attributes (a.days). `type=` converts the text.
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--start", type=date.fromisoformat, default=date(2026, 9, 1))
    p.add_argument("--days", type=int, default=60)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", type=Path, default=Path("data/landing"))
    a = p.parse_args()
    t = generate(a.start, a.days, a.seed, a.out)
    print(f"Wrote {a.days} days to {a.out}: {t}")


# True only when run as a script (python -m generator.generate), not when imported by the tests.
if __name__ == "__main__":
    main()
