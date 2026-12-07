"""Beam batch pipeline: one landing date of order events -> orders, order_lines, dead_letter.

Local:  python -m pipelines.orders_ingest.pipeline --date 2026-09-01 --mode local
GCP:    ... --mode gcp --project P --landing gs://B/landing --runner DataflowRunner \
            --region europe-west4 --temp_location gs://B/tmp
"""

import argparse
import shutil
from datetime import UTC, datetime
from pathlib import Path

import apache_beam as beam
import pyarrow as pa
from apache_beam.io.parquetio import WriteToParquet
from apache_beam.options.pipeline_options import PipelineOptions

from pipelines.orders_ingest import transforms

# Explicit schemas: the contract between ingestion and dbt. (pyarrow for Parquet, BQ for BigQuery.)
PA_SCHEMAS = {
    "orders": pa.schema(
        [
            pa.field(n, pa.string())
            for n in (
                "event_id",
                "event_type",
                "event_ts",
                "order_id",
                "customer_id",
                "store_id",
                "currency",
                "ingest_date",
                "ingested_at",
            )
        ]
    ),
    "order_lines": pa.schema(
        [
            ("event_id", pa.string()),
            ("order_id", pa.string()),
            ("line_no", pa.int64()),
            ("sku", pa.string()),
            ("qty", pa.int64()),
            ("unit_price", pa.float64()),
            ("line_amount", pa.float64()),
            ("ingest_date", pa.string()),
            ("ingested_at", pa.string()),
        ]
    ),
    "dead_letter": pa.schema(
        [
            pa.field(n, pa.string())
            for n in (
                "raw_line",
                "reason",
                "ingest_date",
                "ingested_at",
            )
        ]
    ),
}
BQ_TYPES = {pa.string(): "STRING", pa.int64(): "INTEGER", pa.float64(): "FLOAT"}


def bq_schema(table: str) -> dict:
    return {
        "fields": [
            {"name": f.name, "type": BQ_TYPES[f.type], "mode": "NULLABLE"}
            for f in PA_SCHEMAS[table]
        ]
    }


class ParseFn(beam.DoFn):
    """A DoFn is a per-element function that may emit to several named outputs."""

    def process(self, line):
        try:
            yield transforms.parse_event(line)  # untagged = the main "valid" output
        except ValueError as exc:
            # TaggedOutput routes the element to a side output instead of failing the pipeline.
            yield beam.pvalue.TaggedOutput("dead_letter", {"raw_line": line, "reason": str(exc)})


def run(args, beam_args):
    ingested_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    d = args.date
    if args.mode == "local" and not any(a.startswith("--runner") for a in beam_args):
        beam_args = [*beam_args, "--runner=DirectRunner"]  # Beam 2.77 defaults to Prism otherwise
    options = PipelineOptions(beam_args)

    # `|` applies a transform to a PCollection; the string after `>>` is the step's label.
    with beam.Pipeline(options=options) as p:
        parsed = (
            p
            | "Read" >> beam.io.ReadFromText(f"{args.landing}/orders/date={d}/*.jsonl")
            | "Parse" >> beam.ParDo(ParseFn()).with_outputs("dead_letter", main="valid")
        )
        outputs = {
            "orders": parsed.valid
            | "ToOrders" >> beam.Map(transforms.to_order_row, d, ingested_at),
            # FlatMap: the function returns a list and Beam emits each item separately.
            "order_lines": parsed.valid
            | "ToLines" >> beam.FlatMap(transforms.to_line_rows, d, ingested_at),
            "dead_letter": parsed.dead_letter
            | "ToDead" >> beam.Map(lambda r: {**r, "ingest_date": d, "ingested_at": ingested_at}),
        }
        for table, rows in outputs.items():
            if args.mode == "local":
                out_dir = Path(args.raw) / table / f"date={d}"
                shutil.rmtree(out_dir, ignore_errors=True)  # overwrite this date => idempotent
                rows | f"Write_{table}" >> WriteToParquet(
                    str(out_dir / "part"), PA_SCHEMAS[table], file_name_suffix=".parquet"
                )
            else:
                # "table$YYYYMMDD" targets one day-partition; WRITE_TRUNCATE replaces just it,
                # so re-running a date overwrites instead of appending duplicates.
                rows | f"Write_{table}" >> beam.io.WriteToBigQuery(
                    f"{args.project}:{args.dataset}.{table}${d.replace('-', '')}",
                    schema=bq_schema(table),
                    write_disposition=beam.io.BigQueryDisposition.WRITE_TRUNCATE,
                    create_disposition=beam.io.BigQueryDisposition.CREATE_IF_NEEDED,
                    additional_bq_parameters={"timePartitioning": {"type": "DAY"}},
                )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, help="YYYY-MM-DD landing partition to ingest")
    ap.add_argument("--mode", choices=["local", "gcp"], default="local")
    ap.add_argument("--landing", default="data/landing", help="local path or gs://bucket/landing")
    ap.add_argument("--raw", default="data/raw", help="local output root (local mode)")
    ap.add_argument("--project", help="GCP project (gcp mode)")
    ap.add_argument("--dataset", default="orders_raw")
    args, beam_args = ap.parse_known_args()  # unknown flags (--runner, --region...) go to Beam
    run(args, beam_args)


if __name__ == "__main__":
    main()
