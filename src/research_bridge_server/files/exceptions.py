"""What can be refused when storing a file."""

from research_bridge_server.core.exceptions import InvalidInputError


class FileTooLarge(InvalidInputError):
    """The file exceeds the maximum allowed size of 20 MB."""


class UnsupportedFileType(InvalidInputError):
    """The file type is not allowed."""


class SecretFoundInFile(InvalidInputError):
    """A secret or password was detected inside the file content."""

    def __init__(self, line: int, kind: str) -> None:
        super().__init__(
            f"Refused to save: detected {kind} on line {line}. Remove it and try again."
        )
        self.line = line
        self.kind = kind
