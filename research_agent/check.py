"""The research agent's sensor: a report may cite only files the agent read.

ReadLog is a callback handler. Every tool call in a run reports to it when it starts, the reader subagent's calls
included (task runs the subagent inside the parent's run, so the parent's callbacks reach it), and it keeps the
file each read_document and read_file call asked for. check_sources reads the report's Sources section and fails
any file named there that is not among the files read. It reads text and paths only; no model is called.
"""

from __future__ import annotations

import re
import threading
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

__all__ = ["READ_TOOLS", "ReadLog", "SOURCE_FILE", "SOURCES_LINE", "check_sources", "clean", "same_file"]

SOURCE_FILE = re.compile(r"[\w.\-/]+\.(?:md|markdown|jsonl|json|txt|csv)\b")
SOURCES_LINE = re.compile(r"^\W*sources\b", re.IGNORECASE)
READ_TOOLS = {"read_document": "name", "read_file": "file_path"}


class ReadLog(BaseCallbackHandler):
    """Keeps the file every read_document and read_file call asked for, in the order they were asked."""

    def __init__(self) -> None:
        self.paths: list[str] = []
        self._lock = threading.Lock()

    def on_tool_start(self, serialized: dict, input_str: str, *, inputs: dict | None = None, **kwargs: Any) -> None:
        key = READ_TOOLS.get((serialized or {}).get("name") or "")
        if key and isinstance(inputs, dict) and inputs.get(key):
            with self._lock:
                self.paths.append(str(inputs[key]))


def clean(path: str) -> str:
    """One spelling for a file name: forward slashes, no quotes, no leading slash, no leading dataflow/."""
    text = str(path).strip().strip("`'\"").replace("\\", "/").lstrip("/")
    return text[len("dataflow/"):] if text.startswith("dataflow/") else text


def same_file(a: str, b: str) -> bool:
    """True when one cleaned name is the other, or ends with it after a slash (wiki/shipping.md and shipping.md)."""
    return a == b or a.endswith("/" + b) or b.endswith("/" + a)


def check_sources(report_text: str, read_paths: list[str]) -> dict:
    """Fail any file in the report's Sources section that the agent never read."""
    lines = report_text.splitlines()
    start = next((i for i, line in enumerate(lines) if SOURCES_LINE.match(line.strip())), None)
    if start is None:
        return {"ok": False, "cited": [], "unread": [], "why": "the report has no Sources section"}
    section = [lines[start]]
    for line in lines[start + 1:]:
        if line.lstrip().startswith("#"):
            break
        section.append(line)
    cited = sorted({clean(name) for name in SOURCE_FILE.findall("\n".join(section))})
    if not cited:
        return {"ok": False, "cited": [], "unread": [], "why": "the Sources section names no file"}
    read = {clean(path) for path in read_paths}
    unread = [name for name in cited if not any(same_file(name, path) for path in read)]
    why = "cited but never read: " + ", ".join(unread) if unread else "every cited file was read"
    return {"ok": not unread, "cited": cited, "unread": unread, "why": why}
