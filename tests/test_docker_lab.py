"""The Docker lab's two files and its Docker-down line. No Docker needed."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_broken_dockerfile_differs_only_in_its_workdir():
    good = (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines()
    bad = (ROOT / "Dockerfile.broken").read_text(encoding="utf-8").splitlines()
    assert len(good) == len(bad)
    differ = [(a, b) for a, b in zip(good, bad) if a != b]
    assert differ == [("WORKDIR /app", "WORKDIR /wrong")]


def test_docker_lab_builds_the_broken_image_and_says_when_docker_is_down():
    lab = (ROOT / "labs" / "17_02_06_docker.py").read_text(encoding="utf-8")
    assert '"-f", "Dockerfile.broken"' in lab
    assert "Docker is not running: start Docker Desktop" in lab
    assert '"restart", "dataflow"' in lab
