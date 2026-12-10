"""Filesystem operations constrained to explicitly allowed workspace roots."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Any


class FilesystemError(Exception):
    """An expected filesystem or workspace-policy error."""


def load_allowed_roots(value: str | None = None) -> tuple[Path, ...]:
    """Load and validate workspace roots from MCPFS_ALLOWED_ROOTS.

    Roots are separated with the platform path separator. If the variable is
    unset or empty, the process working directory is the only allowed root.
    """
    if value is None:
        value = os.environ.get("MCPFS_ALLOWED_ROOTS")

    raw_roots = (
        [part.strip() for part in value.split(os.pathsep) if part.strip()]
        if value
        else [str(Path.cwd())]
    )

    roots: list[Path] = []
    for raw_root in raw_roots:
        try:
            root = Path(raw_root).expanduser().resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise FilesystemError(f"Workspace root cannot be resolved: {raw_root}") from exc

        if not root.is_dir():
            raise FilesystemError(f"Workspace root is not a directory: {root}")
        if root not in roots:
            roots.append(root)

    if not roots:
        raise FilesystemError("At least one workspace root must be configured.")

    return tuple(roots)


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def resolve_workspace_path(raw_path: str, roots: tuple[Path, ...]) -> Path:
    """Resolve a user path and reject anything outside the configured roots.

    Relative paths are interpreted relative to the first configured root.
    Absolute paths are accepted only when they resolve inside an allowed root.
    Symlinks are resolved before the workspace boundary is checked.
    """
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise FilesystemError("A non-empty path is required.")

    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute():
        candidate = roots[0] / candidate

    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise FilesystemError(f"Path does not exist or cannot be resolved: {raw_path}") from exc

    if not any(_is_within(resolved, root) for root in roots):
        raise FilesystemError("Access denied: path is outside the configured workspace roots.")

    return resolved


def list_directory(
    raw_path: str,
    roots: tuple[Path, ...],
    max_entries: int = 1000,
) -> dict[str, Any]:
    """Return a bounded, sorted directory listing without following symlinks."""
    if max_entries < 1:
        raise FilesystemError("The directory entry limit must be greater than zero.")

    directory = resolve_workspace_path(raw_path, roots)
    if not directory.is_dir():
        raise FilesystemError(f"Not a directory: {raw_path}")

    entries: list[dict[str, Any]] = []
    try:
        with os.scandir(directory) as iterator:
            for entry in iterator:
                try:
                    if entry.is_symlink():
                        kind = "symlink"
                        size = None
                    elif entry.is_dir(follow_symlinks=False):
                        kind = "directory"
                        size = None
                    elif entry.is_file(follow_symlinks=False):
                        kind = "file"
                        size = entry.stat(follow_symlinks=False).st_size
                    else:
                        kind = "other"
                        size = None
                except OSError:
                    kind = "unknown"
                    size = None

                entries.append({"name": entry.name, "type": kind, "size": size})
    except OSError as exc:
        raise FilesystemError(f"Cannot list directory: {raw_path}") from exc

    entries.sort(key=lambda item: item["name"].casefold())
    truncated = len(entries) > max_entries

    return {
        "directory": str(directory),
        "entries": entries[:max_entries],
        "count": min(len(entries), max_entries),
        "truncated": truncated,
    }


def read_file(
    raw_path: str,
    roots: tuple[Path, ...],
    max_bytes: int = 1_048_576,
) -> dict[str, Any]:
    """Read a UTF-8 text file, enforcing a byte limit before returning content."""
    if max_bytes < 1:
        raise FilesystemError("The file size limit must be greater than zero.")

    target = resolve_workspace_path(raw_path, roots)
    if not target.is_file():
        raise FilesystemError(f"Not a regular file: {raw_path}")

    try:
        with target.open("rb") as stream:
            file_stat = os.fstat(stream.fileno())
            if not stat.S_ISREG(file_stat.st_mode):
                raise FilesystemError(f"Not a regular file: {raw_path}")
            if file_stat.st_size > max_bytes:
                raise FilesystemError(
                    f"File is too large ({file_stat.st_size} bytes; limit is {max_bytes} bytes)."
                )
            data = stream.read(max_bytes + 1)
    except FilesystemError:
        raise
    except OSError as exc:
        raise FilesystemError(f"Cannot read file: {raw_path}") from exc

    if len(data) > max_bytes:
        raise FilesystemError(f"File exceeds the {max_bytes}-byte read limit.")

    try:
        content = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FilesystemError("File is not valid UTF-8 text.") from exc

    return {
        "path": str(target),
        "size": len(data),
        "content": content,
    }
