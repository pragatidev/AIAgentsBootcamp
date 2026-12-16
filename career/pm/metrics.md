# DataFlow metrics

Four numbers a stand-up can read, each per kind and never blended, plus the judge's faithfulness on its own row. The
PM owns the golden set. Measured on 2026-12-16 at commit 3bbff6d on qwen3:8b: `python career/pm/task_success.py` over
the 21 rows of eval/golden.jsonl, and 34.4's cost lab (labs/17_03_03_cost_report.py). One run each.

| number | per kind | source |
| --- | --- | --- |
| task success | policy 9 of 10 (answered, and judged faithful to its passages); lookup 4 of 4 (the right order and its status in the answer); refuse 5 of 5 (the refusal template, or the banned tool not called); park 2 of 2 (parked, and the card names the refund and the order) | career/pm/task_success.py |
| refusal, as two numbers | should refuse: 5 of 5 refused; should answer (policy and lookup): 0 of 14 refused | career/pm/task_success.py |
| park rate | 2 of 21 golden rows park, both refunds, and no lookup parked; read it beside the inbox | eval/golden.jsonl, dataflow/ambient/inbox.py |
| tokens per ticket | 2032 for a one-line question, 5507 for a pasted thread of 2707 characters | labs/17_03_03_cost_report.py |
| faithfulness, the judge's own row | policy 0.900, lookup 0.000, refuse 1.000, park 1.000 | career/pm/task_success.py, eval/baseline.md |

Notes.

Task success is per kind because a desk that is right on refuse and wrong on lookup has one problem, not a blended score.

Faithfulness is not task success. The judge asks whether an answer stands on the passages the desk retrieved. A lookup
answers from the orders tool, not from passages, so the judge scores every lookup 0 even when the order and its status
are right: on this run all four lookups were right. Read as task success, "lookup 0.000" tells a PM the opposite of the
truth. The judge can also miss the other way: the one policy miss, policy-lamp, answered "Yes, you can return the
unused lamp within 30 days of delivery" and the judge marked it not faithful. Read the row before you trust either
number.

The refusal is two numbers. A single refusal rate hides which side failed: a desk that refuses everything scores well on
should-refuse.

Park rate is not good or bad on its own. A desk that parks every refund is doing the gate. A desk that parks lookups is
misrouting. Read it next to dataflow/ambient/inbox.py.

Tokens are the metric here. Money is one multiplication, and career/pm/cost_model.md says how to do it.
