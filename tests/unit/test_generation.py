import json

import pytest
import yaml

from accompaniment.config import Settings
from accompaniment.midi import GenerationError, Melody, Note, PrettyMidiCodec, Style, ValidationService
from accompaniment.neural import GenerationService, ReplayGenerator, ScriptedGenerator, _melody_key
from conftest import FailingRenderer, FakeGenerator, MemoryRenderer


@pytest.mark.unit
@pytest.mark.req("US-05")
def test_generation_service_emits_generating_then_rendering(melody):
    """Checks that creating accompaniment and preparing audio are reported in order."""
    stages = []
    service = GenerationService(FakeGenerator(), ValidationService(), PrettyMidiCodec(), MemoryRenderer())

    service.run(melody, Style.BAROQUE, stages.append)

    assert stages == ["generating", "rendering"]


@pytest.mark.unit
@pytest.mark.req("US-10")
def test_generation_service_returns_render_failure_without_raising(melody):
    """Checks that an audio rendering problem is returned as an error instead of stopping music creation."""
    service = GenerationService(FakeGenerator(), ValidationService(), PrettyMidiCodec(), FailingRenderer())

    result = service.run(melody, Style.BAROQUE)

    assert result.audio_data is None
    assert result.audio_error == "render boom"


@pytest.mark.unit
@pytest.mark.req("US-10")
def test_generation_service_captures_renderer_exception(melody):
    """Checks that an unexpected audio rendering problem is reported clearly."""
    class RaisingRenderer:
        def render(self, midi_data):
            del midi_data
            raise OSError("renderer offline")

    service = GenerationService(FakeGenerator(), ValidationService(), PrettyMidiCodec(), RaisingRenderer())

    result = service.run(melody, Style.BAROQUE)

    assert result.audio_error == "OSError: renderer offline"


@pytest.mark.unit
@pytest.mark.req("US-10")
def test_generation_service_propagates_generator_exception(melody):
    """Checks that a failure while creating accompaniment is reported to the caller."""
    from conftest import FailingGenerator

    service = GenerationService(FailingGenerator(), ValidationService(), PrettyMidiCodec(), MemoryRenderer())

    with pytest.raises(RuntimeError, match="generator boom"):
        service.run(melody, Style.BAROQUE)


@pytest.mark.unit
@pytest.mark.req("US-08")
def test_generation_service_preserves_validation_failure(melody):
    """Checks that accompaniment with no added notes is reported as invalid."""
    from conftest import EchoGenerator

    service = GenerationService(EchoGenerator(), ValidationService(), PrettyMidiCodec(), MemoryRenderer())

    result = service.run(melody, Style.BAROQUE)

    assert not result.validation.is_valid
    assert result.validation.reasons == ["No additional accompaniment notes were produced."]


@pytest.mark.unit
@pytest.mark.req("FR-GN-01")
def test_scripted_generator_is_deterministic_for_seed(melody):
    """Checks that the same music and style produce the same accompaniment each time."""
    first = ScriptedGenerator(seed=19).generate(melody, Style.BAROQUE)
    second = ScriptedGenerator(seed=19).generate(melody, Style.BAROQUE)

    assert first == second


@pytest.mark.unit
@pytest.mark.req("FR-GN-01")
def test_scripted_generator_preserves_melody_and_adds_notes(melody):
    """Checks that generated music keeps the melody and adds accompaniment."""
    generated = ScriptedGenerator(seed=19).generate(melody, Style.BAROQUE)
    report = ValidationService().validate(melody, generated)

    assert report.is_valid
    assert report.added_note_count > 0


@pytest.mark.unit
@pytest.mark.req("FR-GN-01")
def test_scripted_generator_varies_by_style(melody):
    """Checks that changing the music style changes the generated accompaniment."""
    baroque = ScriptedGenerator(seed=19).generate(melody, Style.BAROQUE)
    romantic = ScriptedGenerator(seed=19).generate(melody, Style.ROMANTIC)

    assert baroque != romantic


@pytest.mark.unit
@pytest.mark.req("US-03")
def test_replay_generator_loads_manifest_hit(tmp_path, melody, midi_codec):
    """Checks that a saved accompaniment can be found for a matching melody and style."""
    output = tmp_path / "saved.mid"
    output.write_bytes(midi_codec.encode(Melody([*melody.notes, Note(0.1, 0.2, 48)])))
    (tmp_path / "manifest.json").write_text(
        json.dumps({_melody_key(melody): {"baroque": {"output_midi": "saved.mid"}}}),
        encoding="utf-8",
    )

    notes = ReplayGenerator(tmp_path).generate(melody, Style.BAROQUE)

    assert len(notes) == len(melody.notes) + 1


@pytest.mark.unit
@pytest.mark.req("US-03")
@pytest.mark.parametrize(
    "scenario,expected",
    [
        ("missing", "No demo examples"),
        ("empty", "No demo examples"),
        ("missing-key", "No saved real output"),
        ("unsafe", "outside"),
    ],
)
def test_replay_generator_rejects_missing_or_unsafe_entries(tmp_path, melody, scenario, expected):
    """Checks that missing or unsafe saved examples are rejected."""
    if scenario != "missing":
        manifest = {} if scenario == "empty" else {_melody_key(melody): {}}
        if scenario == "unsafe":
            manifest = {_melody_key(melody): {"baroque": "../outside.mid"}}
        (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(GenerationError, match=expected):
        ReplayGenerator(tmp_path).generate(melody, Style.BAROQUE)


@pytest.mark.unit
@pytest.mark.req("NFR-MP-03")
def test_settings_loads_config_relative_paths(tmp_path):
    """Checks that settings use the configuration file's folder for relative file locations."""
    config = {
        "model": {"name": "fixture/model"},
        "generation": {"top_p": 0.9, "max_events": 12, "random_seed": 7, "output_dir": "runs/out"},
        "rendering": {"backend": "numpy", "sample_rate": 8000},
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")

    settings = Settings.from_yaml(path)

    assert settings.output_dir == tmp_path / "runs/out"
    assert settings.adapter_paths["baroque"] == tmp_path / "artifacts/adapter_baroque/final"
    assert settings.model_dtype == "float32"
    assert settings.rendering.sample_rate == 8000


@pytest.mark.unit
@pytest.mark.req("NFR-MP-03")
@pytest.mark.parametrize("document", ["[]", "model: {}", "model: []\ngeneration: {}\nrendering: {}"])
def test_settings_rejects_invalid_config_shapes(tmp_path, document):
    """Checks that incomplete or incorrectly structured settings are rejected."""
    path = tmp_path / "config.yaml"
    path.write_text(document, encoding="utf-8")

    with pytest.raises(ValueError):
        Settings.from_yaml(path)