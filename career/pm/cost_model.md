# DataFlow cost model

What one ticket costs, as four lines. Tokens and minutes; money only as one dated multiplication. No return line.

| line | measured | source |
| --- | --- | --- |
| tokens by route | 34.4's lab, 2026-12-16, commit 3bbff6d, qwen3:8b: 2032 tokens for a one-line policy question, 5507 for the same question pasted into a 2707-character thread. One run each. | labs/17_03_03_cost_report.py, dataflow/ops/cost.py |
| retries | retry spans live on the tracer. No committed retry rate is in this repo yet, so this line names the source instead of guessing a multiplier. | dataflow/ops/tracer.py |
| evals | the golden run itself: 21 model-graded rows per run, about 12 seconds each on this machine (latency_s 11.59 on the baseline run). Its tokens are not counted by the runner yet, so this line names it as the fixed cost of measuring. | eval/baseline.md, eval/runners/golden.py |
| human minutes | park rate (2 of 21 golden rows) times the minutes a reviewer spends on one card times tickets. The minutes per card are your team's own number; this page does not invent it. | eval/golden.jsonl, dataflow/ambient/inbox.py |

Money is one multiplication: the tokens above times the price of the hosted model your spec names, read on the
provider's own page that day and said with its date. The local model has no per-token bill.

The envelope is those four lines per ticket. The service already has a budget cap and a rate limit; the envelope is what
those caps are set from.

There is no return on this page.
