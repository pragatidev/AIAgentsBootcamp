# %%
"""Lab 6.6: recall by meaning when a memory has no key.

What we build: three notes filed for C-2001 and one for C-2099, in a store with a meaning index on
the local embedder, then one new ticket's text as the query. You type recall: search by meaning inside
the customer's namespace and keep the hits whose score is at or above a floor. Then the same query at
three floors: 0, 0.3, and a floor chosen from the scores on screen.

What you learn: the search runs inside one customer's namespace, so another customer's note never
comes back; a score is a closeness, not a verdict (nearer 1 means closer, the meaning scores from the
foundations section; the RAG part shows how they are made); and a floor is a setting you tune on your
own data, never a truth.

What will be true on your screen: the embedder and its size; every note with its score at floor 0;
the notes left at 0.3; the notes left at the chosen floor; stayed_in_namespace True; and the other
customer's keys, read from its own namespace only. The scores are this run's own.
Run python -m pytest tests/test_lab_04_08.py -q to test your recall.
"""

from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

import config
from dataflow.memory.recall import build_recall_store, file_note

CUSTOMER = "C-2001"
OTHER = "C-2099"
QUERY = "The upload page is slow when I send a big csv."
# Chosen from the scores this lab printed: above the lamp return, below the csv note. Yours may differ.
CHOSEN_FLOOR = 0.5


# %%
# TYPE THIS: recall. Its finished copy is in dataflow/memory/recall.py.
# BREAK: delete the two lines that skip a hit under the floor, and run. Every floor now returns every
# note, the lamp return and the email preference included. Put them back.
def recall(store, customer_id: str, query: str, floor: float = 0.0, limit: int = 5) -> list[dict]:
    """The customer's notes nearest the query, inside their namespace, each at or above the floor."""
    out = []
    for item in store.search(("customers", str(customer_id)), query=query, limit=limit):
        score = 0.0 if item.score is None else float(item.score)
        if score < floor:
            continue
        out.append({"key": item.key, "value": item.value, "score": score, "namespace": item.namespace})
    return out


# %%
print("embed_model", config.EMBED_MODEL)
print("embed_dims", config.EMBED_DIMS)
store = build_recall_store(dims=config.EMBED_DIMS)
file_note(store, CUSTOMER, "csv_upload", "Dashboard breaks when they upload a large csv. Seen in June.")
file_note(store, CUSTOMER, "email_pref", "Customer asked to be emailed, never called.")
file_note(store, CUSTOMER, "lamp_return", "Returned a desk lamp in August. Unused, refunded.")
file_note(store, OTHER, "csv_upload", "A different customer also has csv upload trouble.")
print("query", QUERY)

# %%
every = []
for floor in (0.0, 0.3, CHOSEN_FLOOR):
    hits = recall(store, CUSTOMER, QUERY, floor=floor)
    every.extend(hits)
    print("floor", floor, "hits", [(h["key"], round(h["score"], 4)) for h in hits])
print("stayed_in_namespace", all(h["namespace"] == ("customers", CUSTOMER) for h in every))
print("other_customer_keys", [h["key"] for h in recall(store, OTHER, QUERY)])
