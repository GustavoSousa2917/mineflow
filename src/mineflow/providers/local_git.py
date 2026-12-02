"""Read-only access to local repositories through the Git CLI."""

import hashlib
import math
import os
import re
import selectors
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from ..errors import ConfigurationError, OperationalError
from ..models import CollectionContext

_OBJECT_ID = re.compile(rb"[0-9a-f]+")
_OBJECT_DIRECTORY_STDOUT_BYTES = 65536
_BASE_PROBE_STDOUT_BYTES = 1
_OBJECT_INFO_STDOUT_BYTES = 128


class GitUnavailableError(OperationalError):
    """Git could not be located or executed."""


class GitTimeoutError(OperationalError):
    """A Git invocation exceeded its time limit."""


class GitRepositoryError(OperationalError):
    """The path could not be opened as a Git repository."""


class GitRevisionError(OperationalError):
    """The requested revision could not be resolved to a commit."""


class GitHistoryError(OperationalError):
    """The reachable history or its object data could not be read."""


class GitDiffError(OperationalError):
    """Git could not compare the requested objects."""


class GitObjectError(OperationalError):
    """An object could not be read or its output was inconsistent."""


class GitOutputLimitError(OperationalError):
    """A bounded Git command exceeded its stdout budget."""


def _bounded_output(process: subprocess.Popen, limit: int, timeout: float) -> bytes:
    """Read no more than limit + 1 bytes while sharing a deadline with wait()."""
    deadline = monotonic() + timeout
    assert process.stdout is not None
    output = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise GitTimeoutError("Git operation timed out.")
            chunk = os.read(
                process.stdout.fileno(), min(65536, limit - len(output) + 1)
            )
            if not chunk:
                break
            output.extend(chunk)
            if len(output) > limit:
                raise GitOutputLimitError("Git output exceeded its configured limit.")
    process.wait(timeout=max(0, deadline - monotonic()))
    return bytes(output)


@dataclass(frozen=True)
class _CommitComparison:
    provider: "LocalGitProvider"
    git_dir: Path
    object_directory: str
    oid: str
    base: str | None
    timeout: float

    def __call__(self, patch: bool, max_output: int) -> bytes:
        return self.provider._comparison_output(
            self.git_dir,
            self.object_directory,
            self.oid,
            self.base,
            patch,
            max_output,
            self.timeout,
        )

    def raw(self, max_output: int) -> bytes:
        return self.provider._comparison_output(
            self.git_dir,
            self.object_directory,
            self.oid,
            self.base,
            False,
            max_output,
            self.timeout,
            stats=False,
        )

    def object_info(self, oid: str, max_output: int) -> tuple[str, int] | None:
        _validate_pair(self.oid, oid)
        encoded = oid.encode("ascii")
        response = self._cat(
            ["--batch-check"],
            min(max_output, _OBJECT_INFO_STDOUT_BYTES),
            data=encoded + b"\n",
        )
        if response == encoded + b" missing\n":
            return None
        fields = response.removesuffix(b"\n").split(b" ")
        if (
            not response.endswith(b"\n")
            or len(fields) != 3
            or fields[0] != encoded
            or fields[1] not in (b"blob", b"tree", b"commit", b"tag")
            or not fields[2].isdigit()
        ):
            raise GitObjectError("Invalid object metadata response.")
        return fields[1].decode("ascii"), int(fields[2])

    def blob(self, oid: str, size: int) -> bytes:
        _validate_pair(self.oid, oid)
        try:
            data = self._cat(["blob", oid], size)
        except GitOutputLimitError:
            # The declared size was already checked against the configured limits.
            raise GitObjectError("Object exceeds its declared size.") from None
        if len(data) != size:
            raise GitObjectError("Object size does not match its metadata.")
        algorithm = "sha256" if len(oid) == 64 else "sha1"
        digest = hashlib.new(
            algorithm, f"blob {size}\0".encode("ascii"), usedforsecurity=False
        )
        digest.update(data)
        if digest.hexdigest() != oid:
            raise GitObjectError("Object contents do not match the requested ID.")
        return data

    def _cat(self, args: list[str], limit: int, *, data: bytes | None = None) -> bytes:
        output = self.provider._git(
            [f"--git-dir={self.git_dir}", "cat-file", *args],
            error=GitObjectError("Git could not read the object."),
            data=data,
            max_output=limit,
            timeout=self.timeout,
            object_directory=self.object_directory,
        )
        assert output is not None
        return output


class LocalGitProvider:
    """Read a local repository, using a timeout in seconds for each Git command."""

    name = "local-git"

    def __init__(
        self, path: str | os.PathLike[str], *, ref: str = "HEAD", timeout: float = 30.0
    ) -> None:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ConfigurationError("Git timeout must be positive and finite.")
        if not os.fspath(path):
            raise ConfigurationError("Git repository path must not be empty.")
        self._path = Path(path).absolute()
        self._ref = ref
        self._timeout = timeout

    def _git(
        self,
        args: list[str],
        *,
        error: OperationalError,
        missing_code: int | None = None,
        data: bytes | None = None,
        max_output: int | None = None,
        timeout: float | None = None,
        object_directory: str | None = None,
    ) -> bytes | None:
        if max_output is not None and data is not None and len(data) > 512:
            raise ValueError("Bounded Git commands accept only short input.")
        timeout = self._timeout if timeout is None else timeout
        executable = shutil.which("git")
        if executable is None:
            raise GitUnavailableError("Git executable is unavailable.")
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("GIT_")
        }
        env.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_ATTR_NOSYSTEM="1",
            GIT_OPTIONAL_LOCKS="0",
            GIT_TERMINAL_PROMPT="0",
            GIT_NO_REPLACE_OBJECTS="1",
            GIT_GRAFT_FILE=os.devnull,
            GIT_NO_LAZY_FETCH="1",
            GIT_ALLOW_PROTOCOL="",
        )
        if object_directory is not None:
            env["GIT_OBJECT_DIRECTORY"] = object_directory
        try:
            with subprocess.Popen(
                [executable, "-C", os.fspath(self._path), *args],
                env=env,
                stdin=subprocess.DEVNULL if data is None else subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as process:
                try:
                    if max_output is None:
                        stdout, _ = process.communicate(data, timeout=timeout)
                    else:
                        if data is not None:
                            # One short request fits in the empty pipe before stdout is read.
                            assert process.stdin is not None
                            process.stdin.write(data)
                            process.stdin.close()
                        stdout = _bounded_output(process, max_output, timeout)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
        except subprocess.TimeoutExpired:
            raise GitTimeoutError("Git operation timed out.") from None
        except OSError:
            raise GitUnavailableError("Git could not be executed.") from None
        if process.returncode == missing_code:
            return None
        if process.returncode:
            raise error
        return stdout

    def resolve(self, repository: str, /) -> str | None:
        """Resolve the configured ref to a complete commit ID, or None for unborn HEAD."""
        return self.resolve_context(repository).revision

    def resolve_context(self, repository: str, /) -> CollectionContext:
        """Return the pinned commit and any shallow-history limitation."""
        repo_error = GitRepositoryError("Path is not a readable Git repository root.")
        try:
            valid_path = self._path.is_dir()
        except (OSError, ValueError):
            raise repo_error from None
        if not valid_path:
            raise repo_error

        scope = self._git(
            ["rev-parse", "--show-prefix", "--is-shallow-repository"], error=repo_error
        )
        if scope not in (b"\nfalse\n", b"\ntrue\n"):
            raise repo_error
        limitations = ("shallow_history",) if scope == b"\ntrue\n" else ()
        revision_error = GitRevisionError(
            "Reference could not be resolved to a commit."
        )
        if (
            not self._ref
            or self._ref.startswith("-")
            or any(char in self._ref for char in "\0\n\r")
        ):
            raise revision_error
        revision = self._git(
            [
                "rev-parse",
                "--verify",
                "--quiet",
                "--end-of-options",
                self._ref + "^{commit}",
            ],
            error=revision_error,
            missing_code=1,
        )
        if revision is None:
            if self._ref == "HEAD" and self._is_unborn(repo_error):
                return CollectionContext(repository, None, limitations)
            raise revision_error
        oid = revision.rstrip(b"\n")
        if not _OBJECT_ID.fullmatch(oid):
            raise revision_error
        return CollectionContext(repository, oid.decode("ascii"), limitations)

    def _is_unborn(self, error: GitRepositoryError) -> bool:
        branch = self._git(
            ["symbolic-ref", "--quiet", "--no-recurse", "HEAD"],
            error=error,
            missing_code=1,
        )
        if branch is None or not branch.startswith(b"refs/heads/"):
            raise error
        # show-ref distinguishes an absent target (2) from a broken reference (1).
        target = os.fsdecode(branch.rstrip(b"\n"))
        if (
            self._git(["show-ref", "--exists", target], error=error, missing_code=2)
            is not None
        ):
            raise error
        refs = self._git(
            ["for-each-ref", "--count=1", "--format=%(refname)"], error=error
        )
        return refs == b""

    def iter_commit_objects(self, revision: str, /) -> Iterator[tuple[str, bytes]]:
        """Yield length-framed raw commit objects in Git topological order."""
        history_error = GitHistoryError("Git history could not be read.")
        oid = revision.encode("ascii", errors="replace")
        if not _OBJECT_ID.fullmatch(oid):
            raise history_error
        listing = self._git(
            ["rev-list", "--topo-order", revision, "--"], error=history_error
        )
        assert listing is not None
        ids = listing.splitlines()
        if (
            not listing.endswith(b"\n")
            or not ids
            or ids[0] != oid
            or any(
                len(item) != len(oid) or not _OBJECT_ID.fullmatch(item) for item in ids
            )
        ):
            raise history_error
        yield from self._read_commit_objects(listing, ids)

    def first_parent_range(
        self, start: str, end: str, /, *, limit: int
    ) -> tuple[tuple[str, ...], bool]:
        """Return a bounded, newest-first range, excluding a verified first-parent base."""
        _validate_pair(end, start)
        if type(limit) is not int or not 1 <= limit <= 100000:
            raise ConfigurationError("Invalid first-parent history limit.")
        error = GitHistoryError("Could not verify the first-parent interval.")
        count_result = self._git(
            ["rev-list", "--first-parent", "--count", end, "^" + start, "--"],
            error=error,
            max_output=32,
        )
        if count_result is None or not re.fullmatch(rb"[0-9]{1,20}\n", count_result):
            raise error
        count = int(count_result)
        base = self._git(
            [
                "rev-list",
                "--first-parent",
                f"--skip={count}",
                "--max-count=1",
                end,
                "--",
            ],
            error=error,
            max_output=len(end) + 1,
        )
        if base != start.encode("ascii") + b"\n":
            raise GitHistoryError(
                "The start is not a verifiable first-parent ancestor."
            )
        length = min(count, limit)
        if not length:
            return (), False
        listing = self._git(
            ["rev-list", "--first-parent", f"--max-count={length}", end, "--"],
            error=error,
            max_output=length * (len(end) + 1),
        )
        if listing is None or not listing.endswith(b"\n"):
            raise error
        ids = listing.splitlines()
        if (
            len(ids) != length
            or ids[0] != end.encode("ascii")
            or any(len(oid) != len(end) or not _OBJECT_ID.fullmatch(oid) for oid in ids)
        ):
            raise error
        return tuple(oid.decode("ascii") for oid in ids), count > limit

    def _read_commit_objects(
        self, listing: bytes, ids: list[bytes]
    ) -> Iterator[tuple[str, bytes]]:
        history_error = GitHistoryError("Git history could not be read.")
        output = self._git(["cat-file", "--batch"], error=history_error, data=listing)
        assert output is not None
        frames = BytesIO(output)
        max_size_digits = len(str(len(output)))
        for commit_id in ids:
            line = frames.readline()
            header = line.split()
            if (
                not line.endswith(b"\n")
                or len(header) != 3
                or header[:2] != [commit_id, b"commit"]
                or len(header[2]) > max_size_digits
                or not header[2].isdigit()
            ):
                raise history_error
            size = int(header[2])
            if size > len(output) - frames.tell():
                raise history_error
            payload = frames.read(size)
            if frames.read(1) != b"\n":
                raise history_error
            yield commit_id.decode("ascii"), payload
        if frames.read(1):
            raise history_error

    def has_commit(self, oid: str, /, *, timeout: float) -> bool:
        """Check that a full commit ID can be read locally."""
        _validate_pair(oid, None)
        result = self._git(
            ["cat-file", "-e", oid + "^{commit}"],
            error=GitDiffError("The comparison base could not be read."),
            missing_code=128,
            max_output=_BASE_PROBE_STDOUT_BYTES,
            timeout=timeout,
        )
        return result is not None

    @contextmanager
    def commit_comparison(
        self, oid: str, base: str | None, /, *, timeout: float
    ) -> Iterator[_CommitComparison]:
        """Open an isolated, object-only comparison shared by the requested outputs."""
        _validate_pair(oid, base)
        error = GitDiffError("Git could not prepare the comparison.")
        output = self._git(
            ["rev-parse", "--path-format=absolute", "--git-path", "objects"],
            error=error,
            timeout=timeout,
            max_output=_OBJECT_DIRECTORY_STDOUT_BYTES,
        )
        assert output is not None
        object_directory = os.fsdecode(output.removesuffix(b"\n"))
        if not output.endswith(b"\n") or not os.path.isabs(object_directory):
            raise error
        try:
            temporary = TemporaryDirectory(prefix="mineflow-git-")
        except OSError:
            raise error from None
        with temporary as directory:
            git_dir = Path(directory)
            try:
                (git_dir / "refs").mkdir()
                (git_dir / "HEAD").write_text(
                    "ref: refs/heads/unused\n", encoding="ascii"
                )
                config = "[core]\n\tbare = true\n"
                if len(oid) == 64:
                    config += "\trepositoryformatversion = 1\n[extensions]\n\tobjectFormat = sha256\n"
                else:
                    config += "\trepositoryformatversion = 0\n"
                (git_dir / "config").write_text(config, encoding="ascii")
            except OSError:
                raise error from None

            yield _CommitComparison(self, git_dir, object_directory, oid, base, timeout)

    def _comparison_output(
        self,
        git_dir: Path,
        object_directory: str,
        oid: str,
        base: str | None,
        patch: bool,
        max_output: int,
        timeout: float,
        *,
        stats: bool = True,
    ) -> bytes:
        args = [
            f"--git-dir={git_dir}",
            "-c",
            f"core.attributesFile={os.devnull}",
            "-c",
            "core.quotePath=true",
            f"--attr-source={oid}",
            "diff-tree",
            "-r",
            "--no-commit-id",
            "--no-ext-diff",
            "--no-textconv",
            "--no-color",
            "--no-relative",
            "--ignore-submodules=none",
            "--submodule=short",
            "--find-renames=50%",
            "--rename-empty",
            "-l0",
            "--diff-algorithm=myers",
            "--no-indent-heuristic",
        ]
        if patch:
            args.extend(
                [
                    "--patch",
                    "--full-index",
                    "--unified=3",
                    "--inter-hunk-context=0",
                    "--src-prefix=a/",
                    "--dst-prefix=b/",
                ]
            )
        else:
            args.extend(["--raw", "-z", "--no-abbrev"])
            if stats:
                args.append("--numstat")
        if base is None:
            args.append("--root")
        else:
            args.append(base)
        args.extend([oid, "--"])
        output = self._git(
            args,
            error=GitDiffError("Git could not read the comparison."),
            max_output=max_output,
            timeout=timeout,
            object_directory=object_directory,
        )
        assert output is not None
        return output


def _validate_pair(oid: str, base: str | None) -> None:
    if (
        len(oid) not in (40, 64)
        or not _OBJECT_ID.fullmatch(oid.encode("ascii", errors="replace"))
        or (
            base is not None
            and (
                len(base) != len(oid)
                or not _OBJECT_ID.fullmatch(base.encode("ascii", errors="replace"))
            )
        )
    ):
        raise ValueError("Git comparison requires full hexadecimal object IDs.")
