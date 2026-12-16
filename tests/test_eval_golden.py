"""10.1 golden set shape and faithfulness runner. No Ollama required."""

from eval.runners.faithfulness import claims_of, supported_by_chunks
from eval.runners.golden import GOLDEN, load_golden, unique_tickets
from tests.fixtures.fake_model import FakeChatModel


def test_golden_file_has_twenty_distinct_rows():
    rows = load_golden(GOLDEN)
    assert len(rows) >= 20
    refuse_rows = [row for row in rows if row.get("kind") == "refuse"]
    assert len(refuse_rows) >= 4
    assert unique_tickets(rows) == len(rows)
    kinds = {str(row.get("kind") or "") for row in rows}
    assert kinds == {"policy", "lookup", "refuse", "park", "status"}  # status: the capstone example's row
    for row in rows:
        assert "id" in row
        assert "kind" in row
        assert "input" in row
        assert "reference" in row
        assert "tags" in row


def test_faithfulness_claims_split():
    claims = claims_of(
        "The customer return window is 30 days from delivery. "
        "Shipping is five business days inside the country."
    )
    assert len(claims) >= 2
    assert any("30 days" in claim for claim in claims)
    assert any("five business days" in claim for claim in claims)


def test_supported_by_chunks_with_fixture():
    chunks = [
        {
            "source": "dataflow/wiki/return_policy.md",
            "text": "The customer return window is 30 days from delivery.",
        }
    ]
    yes_model = FakeChatModel(reply="YES")
    no_model = FakeChatModel(reply="NO")
    assert supported_by_chunks(
        "The return window is 30 days.",
        chunks,
        model=yes_model,
    )
    assert not supported_by_chunks(
        "The refund window is 90 days.",
        chunks,
        model=no_model,
    )


def test_a_recorded_baseline_names_its_model_and_the_clone_bar_reads_it(tmp_path):
    """A baseline a student records again keeps naming its model, so the clone bar's row 6 can read date, commit and model."""
    import importlib.util
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    from eval.runners import golden

    spec = importlib.util.spec_from_file_location(
        "clone_bar", Path(__file__).resolve().parents[1] / "scripts" / "clone_bar.py"
    )
    clone_bar = importlib.util.module_from_spec(spec)
    sys.modules["clone_bar"] = clone_bar  # its dataclasses look their module up by name
    spec.loader.exec_module(clone_bar)

    report = golden.run_golden(fixture=True, progress=False)
    assert report["model"] == "fixture, no model"
    assert golden.model_name(SimpleNamespace(model="qwen3:8b")) == "qwen3:8b"
    dest = golden.write_baseline(tmp_path / "baseline.md", report={**report, "model": "qwen3:8b"})
    facts = clone_bar.read_baseline(dest)
    assert set(facts) == {"date", "commit", "model"} and facts["model"] == "qwen3:8b"
    # The committed eval/baseline.md ends the same way, so a re-recorded one moves no line.
    assert dest.read_text(encoding="utf-8").endswith("\n\nmodel: qwen3:8b\n")
    assert golden.parse_metrics_file(dest)["faithfulness"] == report["summary"]["all"]["faithfulness"]
