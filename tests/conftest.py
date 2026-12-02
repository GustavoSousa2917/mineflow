import os
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def git():
    executable = shutil.which("git")
    if executable is None:
        pytest.skip("Git CLI is required for local repository integration tests.")
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_NAME="Ana Exemplo",
        GIT_AUTHOR_EMAIL="ana@example.test",
        GIT_AUTHOR_DATE="2024-02-03T12:00:00+05:30",
        GIT_COMMITTER_NAME="Rui Exemplo",
        GIT_COMMITTER_EMAIL="rui@example.test",
        GIT_COMMITTER_DATE="2024-02-04T08:15:00-03:30",
    )

    def run(path: Path, *args: str, data: bytes | None = None) -> bytes:
        return subprocess.run(
            [executable, "-C", os.fspath(path), *args],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            check=True,
            timeout=10,
        ).stdout

    return run


@pytest.fixture
def repository(tmp_path, git):
    path = tmp_path / "repository with spaces"
    path.mkdir()
    git(path, "init", "--quiet", "--initial-branch=main", "--template=")
    return path


@pytest.fixture
def commit(git):
    def create(path, message="Initial commit"):
        git(
            path,
            "commit",
            "--quiet",
            "--allow-empty",
            "--cleanup=verbatim",
            "--file=-",
            data=message.encode("utf-8"),
        )
        return git(path, "rev-parse", "HEAD").decode("ascii").strip()

    return create
