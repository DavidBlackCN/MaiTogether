"""Source-only distribution checks. Sibling repositories are optional in CI."""
import json
from pathlib import Path
import sys

import pytest

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
from package import FINANCE, finance_files


def test_finance_bundle():
    for folder in FINANCE:
        files = finance_files(folder)
        assert {"plugin.py", "_manifest.json", "config.example.toml", "finance_runtime.py"} <= set(files)
        assert "config.toml" not in files
        assert all(Path(f).suffix in {"", ".py", ".json", ".md", ".toml", ".png"} for f in files)
    example = json.loads((root / "behavior_control.example.json").read_text(encoding="utf-8"))
    assert "davidblackcn." + FINANCE[0] in json.dumps(example)
    assert "davidblackcn." + FINANCE[1] not in json.dumps(example)


def test_workspace_finance_sources():
    dirs = [root.parent / name for name in FINANCE]
    if not all(path.is_dir() for path in dirs):
        pytest.skip("No finance plugin checkouts")
    for path in dirs:
        for name in finance_files(path.name):
            assert (path / name).is_file(), name
    assert len({(path / "finance_runtime.py").read_text(encoding="utf-8") for path in dirs}) == 1
