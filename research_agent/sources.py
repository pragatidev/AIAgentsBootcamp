"""The report's Sources section, written by code from the files the run read, never by the model.

check.py's sensor fails a report that cites a file the agent never read. This module makes that true by construction:
after the run, the Sources section the model wrote is cut and a new one is written from the ReadLog, counting only
the reads that returned a file. The model still writes the body of the report, and the body is not checked: a theme
the model got wrong is still wrong. The sensor stays on as the alarm.

BREAK: set RESEARCH_MODEL_SOURCES=1 and the model's own Sources section is kept. On a real run the sensor can then
go red again: the model cites files it never opened.
"""

from __future__ import annotations

import os
from pathlib import Path

from research_agent.check import SOURCES_LINE
from research_agent.tools import DATAFLOW, _resolve_document

__all__ = ["files_read", "rebuild_sources", "model_sources_kept"]

NONE_READ = "This run read no file, so this report cites none."


def model_sources_kept() -> bool:
    return os.environ.get("RESEARCH_MODEL_SOURCES", "").strip().lower() in {"1", "true", "yes", "on"}


def files_read(read_paths: list[str]) -> list[str]:
    """The files the reads returned, in the order first read. A read that got "not found" or "ambiguous" is no read."""
    seen: list[str] = []
    for path in read_paths:
        resolved = _resolve_document(path)
        if isinstance(resolved, Path):
            name = resolved.relative_to(DATAFLOW).as_posix()
            if name not in seen:
                seen.append(name)
    return seen


def rebuild_sources(report_text: str, read_paths: list[str]) -> str:
    """The report with its Sources section replaced by the files the run read. The body is left as the model wrote it."""
    if model_sources_kept():
        return report_text
    lines = report_text.rstrip().splitlines()
    start = next((i for i, line in enumerate(lines) if SOURCES_LINE.match(line.strip())), None)
    if start is not None:
        end = next((j for j in range(start + 1, len(lines)) if lines[j].lstrip().startswith("#")), len(lines))
        lines = lines[:start] + lines[end:]
    body = "\n".join(lines).rstrip()
    read = files_read(read_paths)
    section = ["## Sources", ""]
    section += ["- " + name for name in read] if read else [NONE_READ]
    section += ["", "_Sources written by code from the files this run read (research_agent/sources.py)._"]
    return (body + "\n\n" if body else "") + "\n".join(section) + "\n"
