# Capstone: the research and report agent

## The spec

- **Job.** Answer one research question about DataFlow's customers from the knowledge base, the wiki and the tickets,
  as a short report on disk with the files it read as its sources. A request outside that sentence is a new spec.
- **Tools.** `list_documents` (read), `read_document` (read), `search_policy` (read), and the deep agent's own file
  tools, which write only notes and the report inside the run's folder. No tool writes to DataFlow.
  Files: `research_agent/tools.py`, `research_agent/agent.py`.
- **Stop.** The run ends when the report is written, when the recursion cap fires (`RECURSION_LIMIT` in
  `research_agent/__main__.py`), or when the door's time cap passes (`RESEARCH_TIME_CAP`, `research_agent/serve.py`).
- **Gate.** None, because nothing is written that a person has not asked for: the agent writes a report, and a person
  reads it before anyone acts on it.
- **Done when.** The four rows of `research_agent/golden.jsonl` score at or above `research_agent/golden_thresholds.toml`
  through the door, and the sensor (`research_agent/check.py`) passes every report.

The guarantee: every file in a report's Sources section was read by the run. The Sources section is written by code
from the read log (`research_agent/sources.py`); the sensor checks it on every report. The body of the report is the
model's, and nothing checks it: a theme can still be wrong.

When not to use it: a ticket with known steps (a drawn graph does that), a question one document answers (one tool
call does that), or anything that must change data (that needs a gate).

## Clone to green

From the repo root, with the course's Python environment and Ollama serving the model `config.py` names:

```
python -m pytest tests/test_research_agent.py tests/test_research_ship.py -q
python -m research_agent.serve
python -m research_agent.smoke http://127.0.0.1:8101
python -m research_agent.golden http://127.0.0.1:8101
docker compose --profile capstone up -d --build research
python scripts/clone_bar.py <your fork> --toml research_agent/clone_bar.toml
```

The tests need no key and no model. The door, the smoke and the golden set run on the real model; one question takes
about a minute on a laptop.
