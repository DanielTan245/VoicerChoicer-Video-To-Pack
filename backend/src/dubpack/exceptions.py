"""Custom exceptions for media processing, ML pipeline, and pack export/import."""

from __future__ import annotations


class DubPackError(Exception):
    """Base exception for all Choicer Voicer Dub-Pack Generator errors."""


class DependencyMissingError(DubPackError):
    """Raised when a required external tool or optional ML dependency is unavailable."""


class ExternalCommandError(DubPackError):
    """Raised when an external CLI tool (ffmpeg, ffprobe, yt-dlp) fails."""

    def __init__(
        self, tool: str, returncode: int, stderr: str, command: list[str] | None = None
    ) -> None:
        self.tool = tool
        self.returncode = returncode
        self.stderr = stderr.strip()
        self.command = command or []
        detail = self.stderr.splitlines()[-1] if self.stderr else f"exit code {returncode}"
        super().__init__(f"{tool} failed (code {returncode}): {detail}")


class ProjectNotFoundError(DubPackError):
    """Raised when a requested project workspace does not exist."""


class PackValidationError(DubPackError):
    """Raised when pack metadata or clips violate Choicer Voicer engine constraints."""


class PackImportError(DubPackError):
    """Raised when an existing pack ZIP or folder cannot be parsed."""
