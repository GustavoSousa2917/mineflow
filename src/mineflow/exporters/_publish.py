"""Stage UTF-8 text in its destination directory and publish complete files."""

import os
import stat
from collections.abc import Callable, Iterable
from contextlib import ExitStack
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TextIO

from ..errors import (
    ExportConflictError,
    ExportDestinationError,
    ExportError,
    ExportWriteError,
)


def destination(value: str | os.PathLike[str]) -> Path:
    try:
        raw_path = os.fspath(value)
    except TypeError:
        raise ExportDestinationError("Invalid destination path.") from None
    if not isinstance(raw_path, str):
        raise ExportDestinationError("Destination must be a text path.")
    # pathlib normalizes a trailing dot, which changes the meaning of a file path.
    if os.path.basename(raw_path) in ("", ".", ".."):
        raise ExportDestinationError("Destination must name a file.")
    path = Path(raw_path)
    try:
        parent = path.parent.resolve(strict=True)
        if not parent.is_dir():
            raise ValueError
        return parent / path.name
    except (OSError, ValueError, RuntimeError):
        raise ExportDestinationError(
            "Invalid destination or missing directory."
        ) from None


def _check(path: Path, overwrite: bool) -> None:
    try:
        kind = path.lstat().st_mode
    except FileNotFoundError:
        return
    except (OSError, ValueError):
        raise ExportDestinationError("Destination cannot be inspected.") from None
    if not (stat.S_ISREG(kind) or stat.S_ISLNK(kind)):
        raise ExportDestinationError(
            "Destination must be a regular file or a symbolic link."
        )
    if not overwrite:
        raise ExportConflictError("Destination already exists.")


def publish(
    jobs: Iterable[tuple[Path, Callable[[TextIO], None]]], /, *, overwrite: bool
) -> tuple[Path, ...]:
    jobs = tuple(jobs)
    if len({path for path, _ in jobs}) != len(jobs):
        raise ExportDestinationError("Export destinations collide.")
    for target, _ in jobs:
        _check(target, overwrite)

    published: list[Path] = []
    try:
        with ExitStack() as cleanup:
            staged = []
            for target, write in jobs:
                with NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    newline="",
                    dir=target.parent,
                    prefix=".mineflow-",
                    suffix=".tmp",
                    delete=False,
                ) as stream:
                    temporary = Path(stream.name)
                    cleanup.callback(temporary.unlink, missing_ok=True)
                    write(stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                staged.append((temporary, target))

            for temporary, target in staged:
                if overwrite:
                    os.replace(temporary, target)
                else:
                    try:
                        os.link(temporary, target)
                    except FileExistsError:
                        raise ExportConflictError(
                            "Destination already exists."
                        ) from None
                published.append(target)
    except ExportError as error:
        error.published_paths = tuple(published)
        raise
    except OSError:
        raise ExportWriteError(
            "Could not write or publish the export.", published_paths=tuple(published)
        ) from None
    return tuple(published)
