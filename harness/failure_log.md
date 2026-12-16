# Failure log

## T-3005 double refund

ticket: T-3005
what happened: the ledger held DF-1010's refund on return; with no guide the desk looked the order up and wrote a second refund
bucket: context_problem (first written as missing_guide)
why: with the tight guide the second refund still landed; with the refunds on file in the lookup result (show_ledger) the desk declined, with or without the guide
closed by: the repeat block before issue_refund and tests/test_harness_control.py

## lookalike claimed refund on a miss

ticket: T-LOOKALIKE-DF-9999
what happened: the run reads like a model limit; lookup_found=False issued=False
bucket: missing_sensor
why: nothing compared the tool result to the reply before it reached the customer
closed by:
