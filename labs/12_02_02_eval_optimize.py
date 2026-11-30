# %%
"""Lab 24.14: evaluator and optimizer on a TalentFlow email.

What we build: a writer drafts an outreach mail to Sarah Chen, an evaluator scores it against the rubric file,
and the writer rewrites until the score reaches the bar or the attempts reach the cap. The rubric is
talentflow/evals/email_rubric_scored.json: five criteria with weights, a bar of 0.9 and a cap of 3. The writer is
the package's, and the evaluator asks the model only for the three scores that need judgment. You type
score_draft, which counts the words and looks for a bracket placeholder in code, then adds the weighted total in
code, and the stop rule.

What you learn: the evaluator and optimizer pattern needs three things written down before it runs: a score, a
bar and a cap. Counting and arithmetic are code, because a model asked to add weighted numbers can get the sum
wrong and still sound sure. A judge only catches what its rubric asks: the writer is told to name the candidate,
the role and a skill, so a judge asked only those three can pass a mail that still says [Your Name]. You find a
gap like that by reading what the judge passed, and you close it with a check, in code when it can be counted.
The cap is the only thing that stops the loop when the judge can never be satisfied, so it is part of the
pattern, not an extra.

What will be true on your screen (lecture 24.14): the model line and the versions, the rubric file, the bar and
the cap, then Sarah Chen's attempts, each with the model's three scores, the word count, the placeholder check,
the code's total and the first line of the draft, then the old evaluator's total for the first draft (the model
adds up the old rubric's four scores itself) beside the code's total on those same four, and why the loop
stopped. Then every TalentFlow candidate once: each draft's attempts on a line, the last line of its final draft,
and how many drafts went back to the writer, cleared the bar on attempt 2, and hit the cap. Then a judge that
never clears the bar, stopped by the cap after 3 attempts. Last the bill for Sarah Chen's run. With the break,
the judge that never clears the bar runs until the recursion limit of 12 stops it with GraphRecursionError.
"""

from importlib.metadata import version
from pathlib import Path
import json
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langgraph.graph import END, START, StateGraph

import config
from dataflow.patterns.meter import bill_line, run_metered, total_bill
from talentflow.graphs.critic import writer
from talentflow.graphs.eval_optimize import EvalState, evaluator, load_rubric
from talentflow.graphs.eval_scored import PLACEHOLDER, SCORED_RUBRIC_PATH, WORD_LIMIT, evaluate
from talentflow.graphs.score_resumes import load_resumes
from tests.fixtures.arch_r1 import JUDGED_LOW, ScriptedChat

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))

RECURSION_LIMIT = 12
rubric_text = SCORED_RUBRIC_PATH.read_text(encoding="utf-8")
rubric = json.loads(rubric_text)
print("rubric", SCORED_RUBRIC_PATH.relative_to(SCORED_RUBRIC_PATH.parents[2]).as_posix())
print(rubric_text)
print("bar", rubric["bar"])
print("cap", rubric["cap"])


# %%
# TYPE THIS: score_draft and stop_reason. The signatures and docstrings are given; you type the rest.
# The package's finished version is score_draft and stop_reason in talentflow/graphs/eval_scored.py
# (lines 52 to 68).
def score_draft(draft: str, judged: dict, rubric: dict) -> dict:
    """The model's three scores, the word count and the placeholder check in code, and the weighted total in code."""
    words = len(draft.split())
    scores = {**judged, "under_180_words": 1.0 if words < WORD_LIMIT else 0.0}
    scores["no_bracket_placeholder"] = 0.0 if PLACEHOLDER.search(draft) else 1.0
    weights = {criterion["id"]: criterion["weight"] for criterion in rubric["criteria"]}
    total = round(sum(weights[key] * float(scores[key]) for key in weights), 4)
    return {**scores, "words": words, "total": total}


def stop_reason(total: float, attempts: int, rubric: dict) -> str:
    """Stop at the bar or at the cap; an empty reason sends the draft back to the writer."""
    if total >= rubric["bar"]:
        return "bar reached"
    if attempts >= rubric["cap"]:
        return "cap hit"
    return ""


# BREAK: in stop_reason, delete the cap branch (the if attempts >= rubric["cap"] line and the return under it)
# and run. Sarah Chen's run may still stop at the bar. The judge that never clears the bar has nothing left to
# stop it: the writer and the evaluator take turns until the recursion limit stops the run with
# GraphRecursionError: Recursion limit of 12 reached without hitting a stop condition. Put it back and run.

# %%
# Given, and walked line by line: the graph. The package's writer and its evaluate node, which asks the model for
# the three judged scores and then calls your score_draft and your stop_reason. The same edges as
# build_eval_scored in the package (talentflow/graphs/eval_scored.py, lines 114 to 118).
def build_eval_desk(model):
    builder = StateGraph(EvalState)
    builder.add_node("writer", lambda state: writer(state, model=model))
    builder.add_node(
        "evaluator",
        lambda state: evaluate(state, model=model, rubric=rubric, score=score_draft, stop=stop_reason),
    )
    builder.add_edge(START, "writer")
    builder.add_edge("writer", "evaluator")
    builder.add_conditional_edges("evaluator", lambda state: END if state.get("stop_reason") else "writer", ["writer", END])
    return builder.compile()


def show_attempts(out: dict) -> None:
    for row in out["history"]:
        s = row["scores"]
        judged = {k: s[k] for k in ("names_the_candidate", "names_the_role", "cites_one_resume_skill")}
        print("attempt", row["attempt"], "judged", judged, "words", s["words"], "under_180_words", s["under_180_words"], "no_bracket_placeholder", s["no_bracket_placeholder"], "code_total", s["total"])
        print("  first_line", row["first_line"])


# %%
loaded = load_resumes()
row = next(r for r in loaded["resumes"] if r["name"] == "Sarah Chen")
sarah = {"name": row["name"], "resume": row["text"], "job": loaded["job"]}
print("candidate", sarah["name"])
bill = run_metered(build_eval_desk(chat), sarah, {"recursion_limit": RECURSION_LIMIT})
out = bill["state"]
show_attempts(out)
first = out["history"][0]
old = evaluator({"draft": first["draft"]}, model=chat)
four = score_draft(first["draft"], first["scores"], load_rubric())["total"]
print("attempt 1 code_total on the old four", four, "| model_total", old["scores"]["total"], "(the old evaluator: the model adds all four itself)")
print("  model's own four", {k: v for k, v in old["scores"].items() if k != "total"})
print("stop", out["stop_reason"], "| attempts", out["attempts"], "| seconds", bill["seconds"])

# %%
# Every candidate once, on all five checks. A draft that leaves a bracket placeholder such as [Your Name] scores
# 0.0 on no_bracket_placeholder, lands under the bar and goes back to the writer, which is handed its scores.
# Read the last line of each final draft too: the check counts brackets, so a draft can pass it and still not be
# a mail you would send.
runs = [run_metered(build_eval_desk(chat), {"name": r["name"], "resume": r["text"], "job": loaded["job"]}, {"recursion_limit": RECURSION_LIMIT}) for r in loaded["resumes"]]
for r, run in zip(loaded["resumes"], runs):
    rows = run["state"]["history"]
    judged = [[h["scores"][k] for k in ("names_the_candidate", "names_the_role", "cites_one_resume_skill")] for h in rows]
    tries = [f"attempt {h['attempt']} judged {j} placeholder {h['scores']['no_bracket_placeholder']} total {h['scores']['total']}" for h, j in zip(rows, judged)]
    print(r["name"], "|", " | ".join(tries), "| stop", run["state"]["stop_reason"])
    print("  last line", (rows[-1]["draft"].strip().splitlines() or [""])[-1])
sent_back = [run for run in runs if run["state"]["attempts"] > 1]
fixed = [run for run in sent_back if run["state"]["history"][1]["scores"]["total"] >= rubric["bar"]]
print("drafts", len(runs), "| sent back", len(sent_back), "| at the bar on attempt 2", len(fixed), "| cap hit", sum(run["state"]["stop_reason"] == "cap hit" for run in runs))
print("every candidate", bill_line(total_bill(runs)))

# %%
# A judge you cannot satisfy: a scripted model from the course's test fixtures that scores every draft low.
# It never calls a real model. The cap is what stops it.
stuck = ScriptedChat(replies=["Hi there, we liked your file."], structured={"JudgedScores": JUDGED_LOW})
stuck_out = build_eval_desk(stuck).invoke(sarah, {"recursion_limit": RECURSION_LIMIT})
print("a judge that never clears the bar")
show_attempts(stuck_out)
print("stop", stuck_out["stop_reason"], "| attempts", stuck_out["attempts"])

# %%
print("note the old evaluator's comparison call and every candidate's run above are not in this bill")
print(bill_line(bill))
