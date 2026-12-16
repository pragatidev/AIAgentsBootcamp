"""The committed .dockerignore keeps secrets and customer data out of the image. No Docker needed."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def rules() -> list[str]:
    text = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]


def test_dockerignore_names_secrets_and_customer_data():
    committed = rules()
    for rule in (
        ".env",  # your keys
        ".venv",  # the virtualenv
        "dataflow/data/*.sqlite",  # checkpoints: parked refunds and their customers
        "dataflow/data/traces",  # traces: every prompt and reply
        "ops/tracing/runs/*.jsonl",  # the HTTP request log
        "deploy/runs/*.json",  # saved requests and replies
    ):
        assert rule in committed, rule


def test_secrets_lab_teaches_the_committed_list_and_never_rewrites_it():
    lab = (ROOT / "labs" / "17_01_06_secrets.py").read_text(encoding="utf-8")
    assert "fnmatch" not in lab
    assert 'root / ".dockerignore").write' not in lab
    assert "FAKE" in lab
