"""MCP stdio server exposing workspace-scoped filesystem tools."""

from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP

from .filesystem import (
    FilesystemError,
    list_directory as list_directory_contents,
    load_allowed_roots,
    read_file as read_text_file,
)


def _positive_env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a positive integer.") from exc
    if value < 1:
        raise RuntimeError(f"{name} must be a positive integer.")
    return value


_ALLOWED_ROOTS = load_allowed_roots()
_MAX_READ_BYTES = _positive_env_int("MCPFS_MAX_READ_BYTES", 1_048_576)
_MAX_DIRECTORY_ENTRIES = _positive_env_int("MCPFS_MAX_DIRECTORY_ENTRIES", 1000)

mcp = FastMCP("MCPFS")


@mcp.tool()
def list_directory(path: str = ".") -> dict:
    """List a directory inside an allowed workspace.

    Relative paths are resolved from the first configured workspace root.
    Symlinks are listed but never followed during directory enumeration.
    """
    try:
        return list_directory_contents(path, _ALLOWED_ROOTS, _MAX_DIRECTORY_ENTRIES)
    except FilesystemError as exc:
        raise ValueError(str(exc)) from exc


@mcp.tool()
def read_file(path: str) -> dict:
    """Read a UTF-8 text file inside an allowed workspace.

    The default maximum file size is 1 MiB. Configure it with
    MCPFS_MAX_READ_BYTES. Paths outside allowed workspace roots are rejected.
    """
    try:
        return read_text_file(path, _ALLOWED_ROOTS, _MAX_READ_BYTES)
    except FilesystemError as exc:
        raise ValueError(str(exc)) from exc


def main() -> None:
    """Run the MCP server over standard input/output."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
