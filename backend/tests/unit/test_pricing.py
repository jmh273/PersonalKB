"""單價、費用計算與查價過期(design D7)。預期值手算。"""

from datetime import date

import pytest

from app.llm.pricing import (
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_PRICES,
    DEFAULT_TEXT_MODEL,
    PriceRow,
    compute_cost,
    is_stale,
)


def test_cost_includes_thinking_tokens_at_the_output_price() -> None:
    price = PriceRow("m", 1.50, 9.00, "2026-12-10")
    # (1000 × 1.50 + (200 + 300) × 9.00) / 1e6 = 6000 / 1e6
    assert compute_cost(price, 1000, 200, 300) == pytest.approx(0.006)


def test_embedding_cost_needs_only_the_input_price() -> None:
    price = PriceRow("e", 0.20, None, "2026-12-10")
    assert compute_cost(price, 5000, 0, 0) == pytest.approx(0.001)


def test_model_not_in_the_table_is_unknown_not_zero() -> None:
    assert compute_cost(None, 1000, 200, 300) is None


def test_missing_output_price_with_output_tokens_is_unknown() -> None:
    price = PriceRow("e", 0.20, None, "2026-12-10")
    assert compute_cost(price, 0, 10, 0) is None
    assert compute_cost(price, 0, 0, 10) is None


def test_missing_input_price_with_input_tokens_is_unknown() -> None:
    assert compute_cost(PriceRow("m", None, 9.0, "2026-12-10"), 5, 0, 0) is None


def test_defaults_match_the_checked_prices() -> None:
    assert DEFAULT_TEXT_MODEL == "gemini-3.5-flash"
    assert DEFAULT_EMBEDDING_MODEL == "gemini-embedding-2"
    assert DEFAULT_PRICES == [
        PriceRow("gemini-3.5-flash", 1.50, 9.00, "2026-12-10"),
        PriceRow("gemini-embedding-2", 0.20, None, "2026-12-10"),
    ]


def test_stale_after_180_days() -> None:
    assert is_stale("2026-12-10", date(2027, 6, 8)) is False  # 剛好 180 天
    assert is_stale("2026-12-10", date(2027, 6, 9)) is True  # 181 天
