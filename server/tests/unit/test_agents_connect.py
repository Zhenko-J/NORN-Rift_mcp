"""agents/connect.md: the start-up guide a fresh Claude follows to connect to RIFT."""

from pathlib import Path

CONNECT = Path(__file__).parents[3] / "agents" / "connect.md"


def test_connect_guide_exists_and_is_short():
    text = CONNECT.read_text(encoding="utf-8")
    assert len(text) < 6000


def test_connect_guide_has_no_yaml_header():
    # The installer build prepends the skill header (name: rift-connect).
    text = CONNECT.read_text(encoding="utf-8")
    assert not text.startswith("---")


def test_connect_guide_names_the_steps():
    text = CONNECT.read_text(encoding="utf-8")
    for word in (
        "get_context",
        "TARGET_LOST",
        "Always Load",
        "Heimdall",
        "Loki",
        "choose_mode",
        "first-session.md",
        "user's language",
    ):
        assert word in text


def test_connect_guide_codes_are_documented_in_readme():
    text = CONNECT.read_text(encoding="utf-8")
    readme = (CONNECT.parents[1] / "README.md").read_text(encoding="utf-8")
    for code in ("PAUSED", "LEASE_HELD", "REVIT_BUSY", "AGENT_CONFLICT", "MODE_REQUIRED"):
        assert code in text and code in readme
