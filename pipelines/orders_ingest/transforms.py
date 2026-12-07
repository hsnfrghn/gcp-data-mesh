"""Pure parse/validate functions. No Beam imports on purpose: they are plain Python, so they can
be unit-tested and reused without a pipeline (Beam just calls them per element)."""

import json
from datetime import datetime


def parse_event(line: str) -> dict:
    """Parse one JSONL line. Raises ValueError("<reason>") for anything malformed."""
    try:
        event = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ValueError(f"bad_json: {exc.msg}") from exc
    if not isinstance(event, dict):
        raise ValueError("bad_json: not an object")  # noqa: TRY004

    for field in ("event_id", "order_id", "event_type"):
        if not event.get(field):
            raise ValueError(f"missing_{field}")

    try:
        # fromisoformat accepts the trailing "Z" from Python 3.11 on.
        datetime.fromisoformat(event["event_ts"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("bad_event_ts") from exc

    for line_item in event.get("lines") or []:
        if not isinstance(line_item.get("qty"), int) or line_item["qty"] <= 0:
            raise ValueError("bad_qty")
        if not isinstance(line_item.get("unit_price"), (int, float)) or line_item["unit_price"] < 0:
            raise ValueError("bad_unit_price")
    return event


def to_order_row(event: dict, ingest_date: str, ingested_at: str) -> dict:
    """One row per event (placed or cancelled); dbt later folds them into one row per order."""
    return {
        "event_id": event["event_id"],
        "event_type": event["event_type"],
        "event_ts": event["event_ts"],
        "order_id": event["order_id"],
        "customer_id": event.get("customer_id"),
        "store_id": event.get("store_id"),
        "currency": event.get("currency"),
        "ingest_date": ingest_date,
        "ingested_at": ingested_at,
    }


def to_line_rows(event: dict, ingest_date: str, ingested_at: str) -> list[dict]:
    """One row per order line. line_no is the 1-based position inside the event."""
    return [
        {
            "event_id": event["event_id"],
            "order_id": event["order_id"],
            "line_no": n,
            "sku": item["sku"],
            "qty": item["qty"],
            "unit_price": item["unit_price"],
            "line_amount": round(item["qty"] * item["unit_price"], 2),
            "ingest_date": ingest_date,
            "ingested_at": ingested_at,
        }
        for n, item in enumerate(event.get("lines") or [], start=1)
    ]
