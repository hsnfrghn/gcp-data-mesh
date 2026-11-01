import filecmp
from datetime import date
from pathlib import Path

from generator.generate import generate


def _files(root: Path) -> list[Path]:
    return sorted(p.relative_to(root) for p in root.rglob("*") if p.is_file())


def test_same_seed_gives_identical_output(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate(date(2026, 9, 1), 3, 42, a)
    generate(date(2026, 9, 1), 3, 42, b)
    files = _files(a)
    assert files == _files(b)
    assert all(filecmp.cmp(a / f, b / f, shallow=False) for f in files)


def test_different_seed_gives_different_output(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate(date(2026, 9, 1), 1, 1, a)
    generate(date(2026, 9, 1), 1, 2, b)
    day = "orders/date=2026-09-01/events.jsonl"
    assert (a / day).read_text() != (b / day).read_text()


def test_bad_data_is_injected(tmp_path):
    totals = generate(date(2026, 9, 1), 10, 42, tmp_path)
    assert totals["malformed"] > 0
    assert totals["duplicates"] > 0
    assert totals["cancelled"] > 0


def test_layout_and_inventory_shape(tmp_path):
    generate(date(2026, 9, 1), 2, 42, tmp_path)
    assert (tmp_path / "products.csv").exists() and (tmp_path / "stores.csv").exists()
    snap = (tmp_path / "inventory/date=2026-09-02/snapshot.csv").read_text().splitlines()
    assert snap[0] == "snapshot_date,store_id,sku,on_hand_qty"
    assert len(snap) - 1 == 6 * 60  # 6 stores x 60 SKUs
