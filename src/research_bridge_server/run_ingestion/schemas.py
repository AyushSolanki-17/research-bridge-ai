"""Requests and responses of run ingestion."""

from pydantic import BaseModel

from research_bridge_server.run_ingestion.import_service import (
    ImportOptions,
)


class ImportRunsRequest(BaseModel):
    """How to read the file. `settings` and `results` name columns, separated by commas."""

    preview: bool = False
    filename: str = ""
    ticket: str | None = None
    experiment: str | None = None
    settings: str = ""
    results: str = ""

    def to_options(self) -> ImportOptions:
        """Return the options that the import understands."""
        return ImportOptions(
            preview=self.preview,
            ticket=self.ticket or None,
            experiment=self.experiment or None,
            setting_columns=_split_columns(self.settings),
            result_columns=_split_columns(self.results),
        )


def _split_columns(text: str) -> tuple[str, ...]:
    return tuple(name.strip() for name in text.split(",") if name.strip())
