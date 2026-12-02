"""Concrete repository providers."""

from .github import GitHubProvider
from .local_git import LocalGitProvider

__all__ = ["GitHubProvider", "LocalGitProvider"]
