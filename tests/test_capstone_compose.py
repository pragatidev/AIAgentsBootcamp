"""The two capstone services in docker-compose.yml, read as data. No Docker.

They sit under their own profile, so `docker compose --profile ship` brings up what it always did. Each runs a door
that exists in the repo, on the image Dockerfile.capstone builds, and reaches the host's Ollama as the desk does.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
SERVICES = COMPOSE["services"]


def test_the_ship_profile_still_brings_up_postgres_and_the_desk_only():
    ship = sorted(name for name, svc in SERVICES.items() if "ship" in (svc.get("profiles") or []) or not svc.get("profiles"))
    assert ship == ["dataflow", "postgres"]
    assert SERVICES["dataflow"]["image"] == "dataflow-desk:${DATAFLOW_TAG:-live}"
    assert SERVICES["dataflow"]["build"]["dockerfile"] == "Dockerfile"


def test_each_capstone_service_runs_a_door_that_exists_on_its_own_port():
    for name, module, port in (("research", "research_agent.serve", 8101), ("talentflow", "talentflow.serve", 8102)):
        svc = SERVICES[name]
        assert svc["profiles"] == ["capstone"]
        assert svc["build"]["dockerfile"] == "Dockerfile.capstone"
        assert svc["build"]["args"]["BASE"] == "${CAPSTONE_BASE:-python:3.11-slim}"
        assert svc["command"][:2] == ["uvicorn", module + ":app"] and svc["command"][-1] == str(port)
        assert svc["ports"] == [f"{port}:{port}"]
        assert svc["environment"]["OLLAMA_BASE_URL"] == SERVICES["dataflow"]["environment"]["OLLAMA_BASE_URL"]
        assert "env_file" not in svc, "no key reaches a capstone container"
        assert f"127.0.0.1:{port}/health" in " ".join(svc["healthcheck"]["test"]), "up --wait needs a healthcheck"
        assert importlib.import_module(module).app is not None


def test_the_capstone_image_installs_the_serve_pins_and_deepagents():
    docker = (ROOT / "Dockerfile.capstone").read_text(encoding="utf-8")
    lines = docker.splitlines()
    assert "ARG BASE=python:3.11-slim" in lines and "FROM ${BASE}" in lines
    assert "HEALTHCHECK NONE" in lines, "no healthcheck inherited from a desk image used as BASE"
    assert "requirements-capstone.txt" in docker and "constraints.txt" in docker
    reqs = (ROOT / "requirements-capstone.txt").read_text(encoding="utf-8").splitlines()
    assert "-r requirements-serve.txt" in reqs
    pinned = [line for line in reqs if line.startswith("deepagents==")]
    assert pinned and pinned[0] in (ROOT / "constraints.txt").read_text(encoding="utf-8").splitlines()
