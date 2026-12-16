"""The serve-only image: what it installs and the one tag compose runs. No Docker needed."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def pins(name: str) -> dict[str, str]:
    out = {}
    for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?==([^\s#]+)", line.strip())
        if m:
            out[m.group(1).lower()] = m.group(2)
    return out


def test_serve_pins_agree_with_constraints():
    serve, course = pins("requirements-serve.txt"), pins("constraints.txt")
    assert {"fastapi", "uvicorn", "langgraph", "langgraph-checkpoint-postgres", "psycopg"} <= set(serve)
    for name in ("fastapi", "starlette", "langgraph-checkpoint-postgres", "psycopg", "psycopg-pool"):
        assert name in course, name
    for name, version in serve.items():
        if name in course:
            assert course[name] == version, (name, version, course[name])


def test_serve_image_leaves_the_course_only_packages_out():
    text = (ROOT / "requirements-serve.txt").read_text(encoding="utf-8").lower()
    for heavy in ("torch", "sentence-transformers", "jupyter", "streamlit", "playwright"):
        assert heavy not in re.sub(r"#.*", "", text), heavy


def test_both_dockerfiles_install_the_serve_file_on_python_311():
    for name in ("Dockerfile", "Dockerfile.broken"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert text.startswith("FROM python:3.11-slim"), name
        assert "pip install --no-cache-dir -r /app/requirements-serve.txt" in text, name


def test_compose_runs_one_tag_and_the_rollback_row_is_a_table():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "image: dataflow-desk:${DATAFLOW_TAG:-live}" in compose
    tenant = (ROOT / "deploy" / "second_tenant.md").read_text(encoding="utf-8").splitlines()
    head = tenant.index("| when | action | image tag |")
    assert tenant[head + 1] == "|---|---|---|"
