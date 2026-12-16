# DataFlow on-call runbook

Health plus one POST. Not a four-cloud playbook.

## Who to call

On-call: the engineer who last deployed the dataflow image.
Escalation: the desk lead who can resume a parked refund.

## Health and ready

GET /health says the process is alive. GET /ready says it can reach its
database; Docker's health check calls /ready.

Expect `{"ok": true, "service": "dataflow"}` from both.

If health does not answer or ready is 503, do not take tickets. Roll back.
See the rollback row in `deploy/second_tenant.md`.

## Smoke after every deploy

`python deploy/smoke.py http://<host>:8000` checks health, ready, one lookup,
one refuse and one park, each asserted. Red is exit 1.

## One POST

POST /run

Header `x-api-key`: the desk key from the environment.
Header `x-actor-id`: optional. The actor is the key's owner; a header naming anyone else gets 403. Each reviewer has their own key. An approve or reject by thread id meets the same allowlist as the ticket that parked it: a key whose owner may not call the refund tools gets ToolNotAllowed, and the refund stays parked.

Body:

```
{"ticket": "Where is order DF-1002?"}
```

Expect a `thread_id` and a reply. A refund parks. Lookup does not.

## Rollback

Before a deploy, tag the image that passed the smoke test as previous:
`docker tag dataflow-desk:live dataflow-desk:previous`.

If the smoke test is red after a deploy, point live back at previous and
restart the dataflow service, then run the smoke test again:

```
docker tag dataflow-desk:previous dataflow-desk:live
docker compose --profile ship up -d dataflow
```

Do not open four clouds. This box is the default.
