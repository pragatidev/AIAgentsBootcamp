# Capstone: the TalentFlow screening pipeline

## The spec

- **Job.** Score a pile of resumes against one job description and give a recruiter a ranked table with a short
  summary they can act on. A request outside that sentence is a new spec.
- **Tools.** None that write. The pipeline reads the job and the resumes it is given (or the repo's ten), and one
  model call scores each resume. Files: `talentflow/graphs/score_resumes.py` (the scoring and the reducer),
  `talentflow/serve.py` (the same map-reduce behind the door).
- **Stop.** The run ends when every resume is scored and the summary is written; each model call stops at the token
  cap `config.py` sets.
- **Gate.** None, because the pipeline never contacts a candidate: a recruiter reads the ranking. An outreach email
  that parks for the recruiter to send is a change of your own, and that one needs a gate.
- **Done when.** `talentflow/golden.jsonl` scores at or above `talentflow/golden_thresholds.toml` through the door, and
  the summary check (`talentflow/check.py`) passes on every run.

The guarantee: the summary names everyone at the top score and says no number the table does not hold. The top line
is written by code from the table (`talentflow/summary.py`); the model writes the sentences after it; the check fails
any summary that names someone not in the table, says a number that is not a score, or leaves out anyone at the top.
The scores themselves are the model's judgment, and they move from run to run: the golden set checks bands, not
exact scores.

When not to use it: deciding who to hire (a person does that, with the table in hand), a pile so large it needs a
queue, or anything that sends a message to a candidate without a person in between.

## Clone to green

From the repo root, with the course's Python environment and Ollama serving the model `config.py` names:

```
python -m pytest tests/test_talentflow_map_reduce.py tests/test_talentflow_ship.py -q
python -m talentflow.serve
python -m talentflow.smoke http://127.0.0.1:8102
python -m talentflow.golden http://127.0.0.1:8102
docker compose --profile capstone up -d --build talentflow
python scripts/clone_bar.py <your fork> --toml talentflow/clone_bar.toml
```

The tests need no key and no model. The ten resumes take under a minute on a laptop.
