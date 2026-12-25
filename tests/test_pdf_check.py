import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "check_rates", Path(__file__).resolve().parents[1] / "scripts" / "check_rates_against_pdf.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_finds_rates_printed_as_dollars_or_cents():
    text = "Customer Charge $33.00 per month 19.90 cents per kWhr 16.69 cents per kWhr"
    assert mod.missing_values(text, [33.00, 0.1990, 0.1669]) == []
    assert mod.missing_values(text, [34.00, 0.2038]) == [34.00, 0.2038]


def test_does_not_match_part_of_a_longer_number():
    assert mod.missing_values("$133.00", [33.00]) == [33.00]
