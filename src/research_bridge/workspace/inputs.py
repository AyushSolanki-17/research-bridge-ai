"""The shapes of text that people and programs may send. Areas build their inputs from these."""

from typing import Annotated

from pydantic import ConfigDict, StringConstraints

STRICT = ConfigDict(extra="forbid")
"""Refuses unknown fields, so that a spelling mistake is not silently ignored."""

NAME_LENGTH = 200
TEXT_LENGTH = 5_000

type Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_LENGTH)
]
"""One required line, such as a title."""

type RequiredText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TEXT_LENGTH)
]

type OptionalText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=TEXT_LENGTH)]
"""May be empty, which means that nothing was written yet."""
