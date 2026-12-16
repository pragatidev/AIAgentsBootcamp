# DataFlow agent spec

One page. Five fields. A team can staff it.

## Job

Answer DataFlow support tickets about orders and policy, and propose refunds for a reviewer. Anything not in that sentence is out of scope.

## Tools

Each tool is read or write. The list is the surface.

| tool | read or write |
| --- | --- |
| lookup_order | read |
| search_policy | read |
| issue_refund | write |
| decline_refund | write (typed miss, no ledger row) |

## Stop

Three lines.

1. The run ends when the reply is sent.
2. The run ends when the step or budget cap fires.
3. The run ends when the desk refuses because it has nothing.

## Gate

issue_refund waits. Lookups never wait. reviewer-1, reviewer-2 and desk-lead may resume a parked refund, and nobody else: that is the allow list in harness/permissions.py (ALLOWED_REFUND_ACTORS), and tests/test_career_pages.py fails if this line and that list ever differ. The actor id rides on every resume. Who resumes which card, how long a card may wait and what a resumer may change: career/pm/gate_policy.md.

## Done-when

eval/golden.jsonl. Twenty-one unique tickets with references, including refusals and parks. The CI gate is scripts/eval_ci.py against eval/thresholds.toml. Done is that file, not a feeling.
