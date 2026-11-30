# %%
"""Lab 26.4: portfolio: the research and report agent v1.

What we build: the finished research agent as a command, python -m research_agent "your question": a question in, a
sourced report on disk out, under research_agent/reports/. And a sensor for its reports: check_sources reads the
report's Sources section and fails any file named there that the agent never read. The files read come from a
ReadLog, a callback on the run that keeps every read_document and read_file call, the reader subagent's included.

What you learn: a report that lists sources is only worth something if the sources were read. A model can name a
real file it never opened, and nothing in the agent stops it. The check is code, no model: what was cited against
what was read. Comparing against every file that exists is the wrong check, because an invented source that
happens to exist passes.

What will be true on your screen (lecture 26.4): the model line and three versions, how many files the knowledge
base holds, the command and what it runs, the question, every file this run wrote, the report with its first lines,
the files the agent read, the sensor's verdict on the report, then the labelled fixture report that cites a file nobody read
and the sensor failing it, a note on the model, and last the bill (R1's run_metered). With the break, the fixture
report passes, because the file it cites exists, though no one opened it.
"""

from importlib.metadata import version
from pathlib import Path
import sys
import time

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

import config
from dataflow.patterns.meter import bill_line, run_metered
from research_agent import agent as research
from research_agent.__main__ import RECURSION_LIMIT
from research_agent.check import SOURCE_FILE, SOURCES_LINE, ReadLog, clean, same_file
from research_agent.tools import document_names
from tests.fixtures.arch_r3 import UNREAD_REPORT, UNREAD_REPORT_READS

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))
print("deepagents", version("deepagents"))
print("knowledge base files", len(document_names()))


# %%
# TYPE THIS: check_sources. The signature and docstring are given; you type the rest.
# The package's finished version is check_sources in research_agent/check.py (lines 49 to 66).
def check_sources(report_text, read_paths):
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


# BREAK: in check_sources, change read_paths in the line read = {clean(path) for path in read_paths} to
# document_names() and run. The check now asks whether each cited file exists, not whether the agent read it: the
# fixture report's terms of service file exists, so the report passes, though no one opened it. Put it back and run.


def say(verdict):
    print("sensor", "PASS" if verdict["ok"] else "FAIL", "|", verdict["why"])


# %%
QUESTION = (
    "Why do customers complain about shipping delays, and which shipping "
    "policy lines apply? Write a short report with sources."
)
print("entry python -m research_agent \"<question>\" runs research_agent/__main__.py lines 33 to 44: a real folder, the agent, one invoke")
print("the lab runs those same steps here so it keeps the files the run read")
print("question", QUESTION)
reads = ReadLog()
clock = time.time() - 1
run = run_metered(
    research.build_research_agent(model=chat, backend=research.make_real_backend()),
    {"messages": [{"role": "user", "content": QUESTION}]},
    {"recursion_limit": RECURSION_LIMIT, "callbacks": [reads]},
)
folder = Path(research.PACKAGE_DIR)
written = sorted(p for p in folder.rglob("*") if p.is_file() and p.stat().st_mtime >= clock and "__pycache__" not in p.parts)
print("files this run wrote", [p.relative_to(folder).as_posix() for p in written])
reports = [p for p in written if p.suffix == ".md" and p.name != "notes.md"]
report = reports[-1] if reports else None
text = report.read_text(encoding="utf-8") if report else ""
if report:
    print("report", report.relative_to(folder).as_posix())
    for line in text.splitlines()[:12]:
        print("   " + line)
else:
    print("report none: the agent wrote no report file")
print("read by the agent", reads.paths)
verdict = check_sources(text, reads.paths)
print("cited in Sources", verdict["cited"])
say(verdict)

# %%
print("fixture report (written by hand for this cell, not by the agent):")
for line in UNREAD_REPORT.splitlines():
    print("   " + line)
print("read by the agent (fixture)", UNREAD_REPORT_READS)
say(check_sources(UNREAD_REPORT, UNREAD_REPORT_READS))
if type(chat).__name__ == "ChatOllama":
    print("note on a local 8B model, which files it reads and which it cites are its choices on the day; the sensor checks whatever it wrote")
else:
    print("note a hosted model chooses its own reads and citations; the sensor checks whatever it wrote")
print(bill_line(run))
