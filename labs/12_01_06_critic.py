# %%
"""Lab 24.12: a critic with evidence on a TalentFlow outreach draft.

What we build: a writer drafts an outreach mail to Sarah Chen, a critic lists what the draft is missing, and the
writer revises once. The writer is the package's (talentflow/graphs/critic.py). You type the critic: it asks the
model for a structured miss list, runs the code's three checks against the evidence (the candidate's name from
the resume, one skill the resume really lists, the role title from the job file), and merges the two lists with
the code's misses first. Then an evidence table: three fixture drafts, each missing one of the three facts, go
through your critic with a model that finds nothing at all, a rubber stamp.

What you learn: reflection only helps when the critic has something outside the model to check against. A
model that wrote a draft, asked whether the draft is good, tends to say yes; a check against the resume and the
job file does not. The code catches what it can count, the model adds what code cannot see, and the writer
revises once, so the loop cannot run on.

What will be true on your screen (lecture 24.12): the model line and the versions, then Sarah Chen's draft, the
miss list with each item's source (code or model), the revision, and the seconds. Then the evidence table: for
each of the three drafts, the fact left out, whether it was caught, how many misses, and whether the revision
equals the draft; the code catches all three. Last the bill for the Sarah Chen run. With the break, the table
drops to zero caught and every revision equals its draft.
"""

from importlib.metadata import version
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langgraph.graph import END, START, StateGraph

import config
from dataflow.patterns.meter import bill_line, run_metered
from talentflow.graphs.critic import (
    CRITIC_FACTS,
    CRITIC_SYSTEM,
    CriticState,
    Misses,
    _code_misses,
    _items_of,
    _merge_misses,
    writer,
)
from talentflow.graphs.score_resumes import load_resumes
from tests.fixtures.arch_r1 import CRITIC_DRAFTS, REVISED, RUBBER_STAMP, ScriptedChat

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))


# %%
# TYPE THIS: the critic node. The signature and docstring are given; you type the rest.
# The package's finished version is critic in talentflow/graphs/critic.py (lines 253 to 287).
def critic(state: CriticState, model=None) -> dict:
    """The model's structured miss list and the code's three checks, merged with the code's misses first."""
    reader = (model or chat).with_structured_output(Misses)
    decision = reader.invoke(
        [
            {"role": "system", "content": CRITIC_SYSTEM},
            {
                "role": "user",
                "content": (
                    "Candidate: " + state["name"]
                    + "\n\nJob description:\n" + state["job"]
                    + "\n\nResume:\n" + state["resume"]
                    + "\n\nDraft:\n" + state["draft"]
                    + "\n\nCheck these three facts: " + ", ".join(CRITIC_FACTS) + "."
                ),
            },
        ]
    )
    coded = _code_misses(state["draft"], state["name"], state["resume"], state["job"])
    merged = _merge_misses(coded, _items_of(decision))
    return {"misses": merged}


# BREAK: change the merged line to merged = _items_of(decision), so the critic returns only what the model found,
# and run. Sarah Chen's miss list is now only the model's, and when the model finds nothing the list is empty and
# the revision equals the draft. The evidence table shows it every time: the rubber stamp finds nothing, so the
# table drops to zero caught and every revision equals its draft. A critic with nothing outside the model to
# check against is a rubber stamp. Put it back and run.

# %%
# Given, and walked line by line: the graph, with the package's writer and your critic. The same edges as
# build_critic in the package (talentflow/graphs/critic.py, lines 310 to 319): the writer drafts, the critic
# lists misses, the writer revises once and the run ends.
def after_writer(state: CriticState) -> str:
    return "critic" if state.get("misses") is None else END


def build_critic_desk():
    builder = StateGraph(CriticState)
    builder.add_node("writer", lambda state: writer(state, model=chat))
    builder.add_node("critic", critic)
    builder.add_edge(START, "writer")
    builder.add_conditional_edges("writer", after_writer, ["critic", END])
    builder.add_edge("critic", "writer")
    return builder.compile()


def source_of(item: dict, state: dict) -> str:
    """code when the code's own check wrote this miss, model otherwise."""
    return "code" if item in _code_misses(state["draft"], state["name"], state["resume"], state["job"]) else "model"


# %%
loaded = load_resumes()
row = next(r for r in loaded["resumes"] if r["name"] == "Sarah Chen")
sarah = {"name": row["name"], "resume": row["text"], "job": loaded["job"]}
bill = run_metered(build_critic_desk(), sarah)
out = bill["state"]
print("candidate", out["name"])
print("draft")
print(out["draft"])
print("miss_list", len(out["misses"]))
for item in out["misses"]:
    print("  ", source_of(item, out), item)
print("revision")
print(out["revision"])
print("revision_equals_draft", out["revision"] == out["draft"], "| seconds", bill["seconds"])

# %%
# The evidence table: three drafts, each missing one fact, through your critic with a rubber-stamp model that
# finds nothing. The stamp is a scripted model from the course's test fixtures; it never calls a real model.
print("evidence table: the model finds nothing (a rubber stamp)")
print("left_out\tcaught\tmisses\trevision_equals_draft")
caught_total = 0
for left_out, starts, draft in CRITIC_DRAFTS:
    stamp = ScriptedChat(replies=[REVISED], structured=RUBBER_STAMP)
    state = {**sarah, "draft": draft}
    misses = critic(state, model=stamp)["misses"]
    caught = any(item["what"].startswith(starts) for item in misses)
    caught_total += caught
    revision = writer({**state, "misses": misses}, model=stamp)["revision"]
    print(f"{left_out}\t{'yes' if caught else 'no'}\t{len(misses)}\t{revision == draft}")
print("caught", caught_total, "of", len(CRITIC_DRAFTS))

# %%
print(bill_line(bill))
