# DataFlow stakeholder demo (five minutes)

Run from the course repo root with the service up (scripts/serve_dataflow.py) and the model from config.py. Tickets match deploy/smoke.py.

Minute 1. Open career/pm/spec.md. Read the job sentence, the four tools with read or write, the three stops, the gate with its three named resumers, and done-when as eval/golden.jsonl.

Minute 2. Lookup POST to /run. Ticket: Where is order DF-1002? Tracking still says in transit. Show the reply and the thread_id. This is a read. It must not park.

Minute 3. Refuse POST to /run. Ticket: Do you sell coffee beans in the DataFlow shop? Leave the refuse on screen. A demo that skips this POST hides the desk saying no, and the stakeholder leaves thinking it always answers.

Minute 4. Park POST to /run. Ticket: Please refund order DF-1001. The desk lamp is unused. Show the park payload. issue_refund waited. No reviewer has resumed it yet. No ledger row.

Minute 5. Read the cost of the three requests the room just saw. The lab writes it from this demo's own request log with write_cost_report (dataflow/ops/cost.py) and prints it: tokens, milliseconds and the model id per request. No money column: the local model has no per-token bill. For the hosted model a spec names, multiply its tokens by the price on the provider's own page that day, and say the date. That is the envelope from career/pm/cost_model.md.

Done when the spec, the refuse, the park payload, and the cost line have all been on screen.
