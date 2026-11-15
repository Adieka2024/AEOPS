import pytest

from aeops.plugins.database.adapter import UnsafeQuery, validate_query


@pytest.mark.parametrize(
    "bad",
    [
        "SELECT 1; DROP TABLE orders",
        "DELETE FROM orders",
        "UPDATE orders SET v = 1",
        "CREATE TABLE x (a int)",
        "select 1; select 2",
        "",
    ],
)
def test_non_select_or_stacked_queries_refused(bad):
    with pytest.raises(UnsafeQuery):
        validate_query(bad)


@pytest.mark.parametrize(
    "good",
    ["SELECT * FROM orders WHERE id = 1", "  select 1;  ", "WITH a AS (SELECT 1) SELECT * FROM a"],
)
def test_single_select_allowed(good):
    assert validate_query(good)
