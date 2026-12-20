from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _run(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def test_ai_guides_have_identical_validated_examples_and_synced_schema() -> None:
    checked = _run("check_ai_configuration_guides.py")
    assert "6 pass, 8 fail; parity OK" in checked.stdout
    synced = _run("export_ai_config_schema.py", "--check")
    assert synced.returncode == 0


def test_both_guides_are_standalone_bilingual_entrypoints() -> None:
    english = (ROOT / "docs" / "ai" / "CONFIGURATION.md").read_text(encoding="utf-8")
    chinese = (ROOT / "docs" / "ai" / "CONFIGURATION.zh-CN.md").read_text(encoding="utf-8")
    assert "## 8. Copyable standard prompt" in english
    assert "## 8. 可直接复制的标准提示词" in chinese
    assert "<!-- BEGIN GENERATED SCHEMA SNAPSHOT -->" in english
    assert "<!-- BEGIN GENERATED SCHEMA SNAPSHOT -->" in chinese
    # Internal generated snapshot bytes must be identical.
    for marker in ("default_project", "literal_choices"):
        assert marker in english and marker in chinese
    # Do not point readers at implementation-history records as prerequisites.
    assert "FINAL-VALIDATION" not in english and "FINAL-VALIDATION" not in chinese

    for text, heading in [
        (english, "## 1. Quick start"),
        (chinese, "## 1. 快速开始"),
    ]:
        section = text.split(heading, 1)[1].split("\n## ", 1)[0]
        steps = re.findall(r"^\d+\. ", section, flags=re.M)
        assert steps == ["1. ", "2. ", "3. "], steps
        assert len(section) < 1200
        assert "seiscanvas validate" in section and "seiscanvas web" in section


def test_readme_and_user_guide_expose_both_languages_and_exact_prompts() -> None:
    english = (ROOT / "docs" / "ai" / "CONFIGURATION.md").read_text(encoding="utf-8")
    chinese = (ROOT / "docs" / "ai" / "CONFIGURATION.zh-CN.md").read_text(encoding="utf-8")
    prompts = [
        re.search(r"## 8\..*?\n\n```text\n(.*?)\n```", text, re.S).group(1)
        for text in (english, chinese)
    ]
    for path in [ROOT / "README.md", ROOT / "docs" / "user-guide" / "README.md"]:
        text = path.read_text(encoding="utf-8")
        for prompt in prompts:
            assert prompt in text, f"missing exact copyable prompt in {path}"
        assert "docs/ai/CONFIGURATION.md" in text or "../ai/CONFIGURATION.md" in text
        assert "docs/ai/CONFIGURATION.zh-CN.md" in text or "../ai/CONFIGURATION.zh-CN.md" in text
