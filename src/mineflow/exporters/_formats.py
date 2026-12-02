"""Built-in JSON and CSV export strategies."""

import csv
from dataclasses import dataclass
from typing import Literal, TextIO

from ..errors import ExportConfigurationError, ExportSerializationError
from ..models import CollectionResult
from ._encoding import SCHEMA_VERSION, token


class JSONExporter:
    """Write one JSON document, serializing records incrementally."""

    def write(
        self, result: CollectionResult, stream: TextIO, /, *, include_manifest: bool
    ) -> None:
        header = token(
            {
                "schema_version": SCHEMA_VERSION,
                "kind": "collection",
                "resource": result.manifest.request.resource,
                "status": result.status,
                "record_count": len(result.records),
            }
        )
        stream.write(header[:-1])
        stream.write(',"records":[')
        for index, record in enumerate(result.records):
            if index:
                stream.write(",")
            stream.write(token(record))
        stream.write("]")
        if include_manifest:
            stream.write(',"manifest":')
            stream.write(token(result.manifest))
        stream.write("}\n")


@dataclass(frozen=True)
class CSVExporter:
    """Write one CSV table containing JSON tokens in its cells."""

    mode: Literal["spreadsheet", "interchange"] = "spreadsheet"

    def __post_init__(self) -> None:
        if self.mode not in ("spreadsheet", "interchange"):
            raise ExportConfigurationError("Unknown CSV mode.")

    def write(
        self, result: CollectionResult, stream: TextIO, /, *, include_manifest: bool
    ) -> None:
        if include_manifest:
            raise ExportConfigurationError("CSV manifests require a separate file.")
        columns = _columns(result)
        writer = csv.writer(stream)
        writer.writerow(self._cell(column) for column in columns)
        for record in result.records:
            writer.writerow(
                self._cell(record[column]) if column in record else ""
                for column in columns
            )

    def _cell(self, value: object) -> str:
        encoded = token(value)
        if self.mode == "spreadsheet" and (
            type(value) is str or encoded.startswith('"')
        ):
            # CSV quoting alone is not a spreadsheet text marker.
            return "'" + encoded
        return encoded


def _columns(result: CollectionResult) -> tuple[str, ...]:
    selected = result.manifest.request.fields
    allowed = None if selected is None else set(selected)
    columns: dict[str, None] = {}
    for record in result.records:
        for key in record:
            if type(key) is not str:
                raise ExportSerializationError("Exported mapping keys must be strings.")
            if allowed is None:
                columns[key] = None
            elif key not in allowed:
                raise ExportSerializationError(
                    "A record contains fields outside the declared projection."
                )
    return tuple(columns) if selected is None else tuple(selected)
