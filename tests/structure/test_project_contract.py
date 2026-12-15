from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import yaml

from accompaniment.config import Settings

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.structure
@pytest.mark.req("NFR-MP-03")
def test_config_yaml_contains_settings_fields():
    """Checks that the settings file contains values the music service can load."""
    config_path = ROOT / "config.yaml"
    source = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    settings = Settings.from_yaml(config_path)

    assert settings.model_name == source["model"]["name"]
    assert settings.model_dtype == source["model"]["dtype"]
    assert settings.top_p == source["generation"]["top_p"]
    assert settings.max_events == source["generation"]["max_events"]
    assert settings.random_seed == source["generation"]["random_seed"]
    assert settings.rendering.backend == source["rendering"]["backend"]
    assert settings.rendering.sample_rate == source["rendering"]["sample_rate"]


@pytest.mark.structure
@pytest.mark.req("FR-OP-03")
def test_project_entry_points_resolve_to_importable_modules():
    """Checks that each advertised command points to an available part of the project."""
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    entry_points = project["project"]["scripts"]

    assert set(entry_points) == {
        "accompaniment-data",
        "accompaniment-generate",
        "accompaniment-train",
        "accompaniment-evaluate",
    }
    for entry_point in entry_points.values():
        module_name, callable_name = entry_point.split(":")
        assert importlib.util.find_spec(module_name) is not None
        assert callable_name.isidentifier()