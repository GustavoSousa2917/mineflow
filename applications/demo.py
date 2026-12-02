"""Small deterministic Git and GitHub fixtures for all CLI demonstrations."""

import json
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from mineflow import Miner
from mineflow.http import HTTPResponse

REPOSITORY = "demo/mineflow"
BEFORE = """class Subject:
    def notify(self):
        pass
"""
AFTER = """class Subject:
    def __init__(self):
        self.listeners = []

    def register(self, listener):
        self.listeners.append(listener)

    def notify(self):
        for listener in self.listeners:
            listener.update()
"""


@contextmanager
def fixture():
    with tempfile.TemporaryDirectory(prefix="mineflow-reuse-") as temporary:
        path = Path(temporary)
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("GIT_")
        }
        env.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_AUTHOR_NAME="Synthetic Author",
            GIT_COMMITTER_NAME="Synthetic Author",
            GIT_AUTHOR_EMAIL="synthetic@example.test",
            GIT_COMMITTER_EMAIL="synthetic@example.test",
        )

        def git(*args):
            return subprocess.run(
                ["git", "-C", str(path), *args],
                env=env,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=10,
            ).stdout

        def commit(date, message):
            env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
            git("add", "--all")
            git("commit", "--quiet", "--no-verify", "-m", message)
            return git("rev-parse", "HEAD").decode().strip()

        git(
            "init",
            "--quiet",
            "--template=",
            "--initial-branch=main",
            "--object-format=sha1",
        )
        (path / "subject.py").write_text(BEFORE, encoding="utf-8")
        base = commit("2025-01-01T00:00:00Z", "feat: synthetic base")
        (path / "subject.py").write_text(AFTER, encoding="utf-8")
        sha = commit("2025-03-01T00:00:00Z", "refactor: synthetic Observer #9")
        (path / "subject.py").write_text(AFTER + "\n# revised\n", encoding="utf-8")
        middle = commit("2025-04-01T00:00:00Z", "docs: synthetic note")
        (path / "subject.py").write_text(BEFORE, encoding="utf-8")
        end = commit("2025-05-01T00:00:00Z", "refactor: synthetic follow-up")
        yield path, base, sha, middle, end


def github(sha):
    author = {"login": "synthetic"}
    issue = {
        "id": 9,
        "number": 9,
        "title": "Synthetic issue",
        "body": "Explicit request in fixture.",
        "state": "closed",
        "created_at": "2025-02-01T00:00:00Z",
        "closed_at": "2025-02-02T00:00:00Z",
        "labels": [{"name": "demo"}],
        "comments": 1,
    }
    fixtures = {
        f"commits/{sha}/pulls": [
            {"id": 10, "number": 10, "body": "See #9", "title": "Synthetic PR"}
        ],
        "pulls/10/commits": [
            {"sha": sha, "commit": {"message": "refactor: synthetic Observer"}}
        ],
        "pulls/10/comments": [{"id": 1, "body": "See #9", "user": author}],
        "issues": [
            issue,
            {"id": 10, "number": 10, "pull_request": {}, "state": "open"},
        ],
        "issues/9": issue,
        "issues/9/comments": [
            {"id": 2, "body": "Synthetic discussion", "user": author}
        ],
        "issues/10": {"number": 10, "pull_request": {}},
        "issues/10/comments": [{"id": 3, "body": "See #9", "user": author}],
        "releases": [
            {
                "id": 11,
                "tag_name": "v1",
                "published_at": "2025-01-01T00:00:00Z",
                "draft": False,
                "prerelease": False,
            },
            {
                "id": 12,
                "tag_name": "v2",
                "published_at": "2025-02-01T00:00:00Z",
                "draft": False,
                "prerelease": True,
            },
        ],
        "tags": [{"name": tag, "commit": {"sha": sha}} for tag in ("v1", "v2", "v3")],
    }

    def transport(url, headers, timeout, max_bytes, /):
        route = urlsplit(url).path.removeprefix(f"/repos/{REPOSITORY}/")
        return HTTPResponse(
            200,
            {"content-type": "application/json"},
            json.dumps(fixtures[route]).encode(),
        )

    return Miner.from_github(REPOSITORY, transport=transport, use_env_token=False)
