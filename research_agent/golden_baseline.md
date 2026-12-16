date: 2026-12-16
commit: 20fcb15
model: qwen3:8b

Three runs of research_agent/golden.py through the door (python -m research_agent.serve), one after another, on
Ollama 0.40.22, Python 3.11.9, at commit 20fcb15. The commit that adds this file also adds the thresholds and one
print line in golden.py; the code the runs ran is unchanged. The thresholds in golden_thresholds.toml come from these
runs. In run 1 the return-reasons row read two files and wrote no report: the door answered "the agent wrote no
report", and that is the sensor's FAIL.

## run 1

rows: 4
seconds: 177.6
sensor_green 0.750
must_read_recall 1.000

shipping-delays sensor=PASS must_read=['wiki/shipping.md'] read=['wiki/shipping.md']
return-reasons sensor=FAIL must_read=['wiki/return_policy.md'] read=['knowledge_base/legal_compliance/terms_of_service.markdown', 'wiki/return_policy.md']
plan-pricing sensor=PASS must_read=['knowledge_base/business_data/billing_and_pricing.csv'] read=['knowledge_base/business_data/billing_and_pricing.csv']
no-answer-store-pickup sensor=PASS must_read=[] read=['data/tickets.jsonl']

## run 2

rows: 4
seconds: 167.1
sensor_green 1.000
must_read_recall 1.000

shipping-delays sensor=PASS must_read=['wiki/shipping.md'] read=['wiki/shipping.md']
return-reasons sensor=PASS must_read=['wiki/return_policy.md'] read=['knowledge_base/legal_compliance/terms_of_service.markdown', 'wiki/return_policy.md']
plan-pricing sensor=PASS must_read=['knowledge_base/business_data/billing_and_pricing.csv'] read=['knowledge_base/business_data/billing_and_pricing.csv']
no-answer-store-pickup sensor=PASS must_read=[] read=['data/tickets.jsonl']

## run 3

rows: 4
seconds: 185.2
sensor_green 1.000
must_read_recall 1.000

shipping-delays sensor=PASS must_read=['wiki/shipping.md'] read=['wiki/shipping.md']
return-reasons sensor=PASS must_read=['wiki/return_policy.md'] read=['knowledge_base/legal_compliance/terms_of_service.markdown', 'wiki/return_policy.md']
plan-pricing sensor=PASS must_read=['knowledge_base/business_data/billing_and_pricing.csv'] read=['knowledge_base/business_data/billing_and_pricing.csv']
no-answer-store-pickup sensor=PASS must_read=[] read=['data/tickets.jsonl']

