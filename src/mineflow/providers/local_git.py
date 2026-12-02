"""Read-only access to local repositories through the Git CLI."""

import math
import os
import re
import shutil
import subprocess
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

from ..errors import ConfigurationError, OperationalError
from ..models import CollectionContext

_OBJECT_ID = re.compile(rb"[0-9a-f]+")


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
    ) -> bytes | None:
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
            GIT_OPTIONAL_LOCKS="0",
            GIT_TERMINAL_PROMPT="0",
            GIT_NO_REPLACE_OBJECTS="1",
            GIT_GRAFT_FILE=os.devnull,
            GIT_NO_LAZY_FETCH="1",
            GIT_ALLOW_PROTOCOL="",
        )
        try:
            with subprocess.Popen(
                [executable, "-C", os.fspath(self._path), *args],
                env=env,
                stdin=subprocess.DEVNULL if data is None else subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as process:
                try:
                    stdout, _ = process.communicate(data, timeout=self._timeout)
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
