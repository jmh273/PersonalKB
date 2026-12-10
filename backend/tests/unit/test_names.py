import pytest

from app.services.library.names import InvalidNameError, unique_title, validate_category_name


@pytest.mark.parametrize(
    ("bad", "fragment"),
    [
        ("A/B", "不能用的字元"),
        ("a\tb", "不能用的字元"),
        (".index", "開頭"),
        ("abc.", "結尾"),
        ("CON", "保留"),
        ("con.txt", "保留"),
        ("COM1", "保留"),
        ("字" * 101, "100"),
        ("   ", "空白"),
    ],
)
def test_each_name_rule_rejects_its_violation(bad: str, fragment: str) -> None:
    with pytest.raises(InvalidNameError) as info:
        validate_category_name(bad)
    assert fragment in str(info.value)


def test_a_valid_name_passes_and_is_trimmed() -> None:
    assert validate_category_name("會議") == "會議"
    assert validate_category_name("  會議  ") == "會議"
    assert validate_category_name("字" * 100) == "字" * 100


def test_title_without_conflict_is_unchanged() -> None:
    assert unique_title("週會", []) == "週會"


def test_title_conflict_gets_the_first_free_number() -> None:
    assert unique_title("週會", ["週會"]) == "週會 (2)"
    assert unique_title("週會", ["週會", "週會 (2)"]) == "週會 (3)"


def test_title_comparison_ignores_case() -> None:
    assert unique_title("WEEKLY", ["weekly"]) == "WEEKLY (2)"
