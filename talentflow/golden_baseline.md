date: 2026-12-16
commit: c96ab1a
model: qwen3:8b

Three runs, one call of talentflow/golden.py --runs 3 through the door (python -m talentflow.serve), each over the ten
resumes, on Ollama 0.40.22, Python 3.11.9, at commit c96ab1a. The commit that adds this file also adds the
thresholds; the code the runs ran is unchanged. The thresholds in golden_thresholds.toml come from these runs.

run 1 seconds 49.6 anchors_in_band 1.000 invariants 1.000
  anchor-alex IN band ['strong'] 80-100 got 95 strong
  anchor-emily IN band ['strong'] 80-100 got 95 strong
  anchor-robert IN band ['no'] 0-40 got 10 no
  anchor-john IN band ['no'] 0-50 got 20 no
  pile HOLDS
run 2 seconds 38.6 anchors_in_band 1.000 invariants 1.000
  anchor-alex IN band ['strong'] 80-100 got 95 strong
  anchor-emily IN band ['strong'] 80-100 got 95 strong
  anchor-robert IN band ['no'] 0-40 got 10 no
  anchor-john IN band ['no'] 0-50 got 20 no
  pile HOLDS
run 3 seconds 57.4 anchors_in_band 1.000 invariants 1.000
  anchor-alex IN band ['strong'] 80-100 got 95 strong
  anchor-emily IN band ['strong'] 80-100 got 95 strong
  anchor-robert IN band ['no'] 0-40 got 10 no
  anchor-john IN band ['no'] 0-50 got 20 no
  pile HOLDS
