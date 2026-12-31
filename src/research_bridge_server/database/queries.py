"""Parts of queries that every repository can use."""

from collections.abc import Collection

from sqlalchemy import ColumnElement, String, any_, literal
from sqlalchemy.dialects.postgresql import ARRAY


def is_one_of(column: ColumnElement[str], values: Collection[str]) -> ColumnElement[bool]:
    """Match any of these texts, however many there are.

    `IN` sends one parameter for each value, and PostgreSQL takes at most 65,535. This sends one.
    """
    return column == any_(literal(list(values), ARRAY(String)))
