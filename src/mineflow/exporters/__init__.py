"""Built-in strategies and routing for explicit result export."""

from collections.abc import Callable
from os import PathLike
from pathlib import Path
from typing import TextIO

from ..contracts import Exporter
from ..errors import ExportConfigurationError, ExportFormatError
from ..models import CollectionResult, ExecutionManifest
from ._encoding import write_manifest
from ._formats import CSVExporter, JSONExporter
from ._publish import destination, publish

__all__ = ["CSVExporter", "JSONExporter"]


def _strategy(
    path: Path, format: str | None, exporter: Exporter | None
) -> tuple[Exporter, str]:
    suffix = path.suffix.lower().removeprefix(".")
    if exporter is not None:
        if format is not None or not callable(getattr(exporter, "write", None)):
            raise ExportConfigurationError(
                "Supply a valid exporter or a built-in format."
            )
        if not isinstance(exporter, (JSONExporter, CSVExporter)):
            return exporter, "custom"
        selected = "json" if isinstance(exporter, JSONExporter) else "csv"
    else:
        if format is not None and type(format) is not str:
            raise ExportFormatError("Export format must be a string.")
        selected = suffix if format is None else format.lower()
    if selected not in ("json", "csv"):
        raise ExportFormatError("Unknown export format.")
    if suffix and suffix != selected:
        raise ExportFormatError(
            "Destination extension conflicts with the export format."
        )
    if exporter is None:
        exporter = JSONExporter() if selected == "json" else CSVExporter()
    return exporter, selected


def export_result(
    result: CollectionResult,
    path: str | PathLike[str],
    /,
    *,
    format: str | None,
    overwrite: bool,
    include_manifest: bool,
    exporter: Exporter | None,
) -> tuple[Path, ...]:
    if type(overwrite) is not bool or type(include_manifest) is not bool:
        raise ExportConfigurationError("Export flags must be boolean.")
    target = destination(path)
    strategy, selected = _strategy(target, format, exporter)

    def write(stream: TextIO) -> None:
        outcome = strategy.write(
            result, stream, include_manifest=include_manifest and selected == "json"
        )
        if outcome is not None:
            raise TypeError("Exporter.write() must return None.")

    jobs: list[tuple[Path, Callable[[TextIO], None]]] = [(target, write)]
    if include_manifest and selected != "json":
        metadata = {"format": selected, "record_count": len(result.records)}
        if isinstance(strategy, CSVExporter):
            metadata["csv_mode"] = strategy.mode
        jobs.append(
            (
                target.with_suffix(".manifest.json"),
                lambda stream: write_manifest(result.manifest, stream, export=metadata),
            )
        )
    return publish(jobs, overwrite=overwrite)


def export_manifest(
    manifest: ExecutionManifest, path: str | PathLike[str], /, *, overwrite: bool
) -> Path:
    if type(overwrite) is not bool:
        raise ExportConfigurationError("Export flags must be boolean.")
    target = destination(path)
    if target.suffix and target.suffix.lower() != ".json":
        raise ExportFormatError("Manifest destinations must use the JSON format.")
    return publish(
        [(target, lambda stream: write_manifest(manifest, stream))], overwrite=overwrite
    )[0]
