import io

import pretty_midi
import pytest
from scipy.io import wavfile

from accompaniment.midi import (
    Melody,
    Note,
    PrettyMidiCodec,
    balance_melody_accompaniment,
    render_wav,
)
from conftest import make_midi_bytes


@pytest.mark.unit
@pytest.mark.req("US-04", "US-07")
def test_codec_roundtrips_non_drum_note_values(midi_codec):
    """Checks that saved and reopened music keeps each note's pitch, strength, and timing."""
    source = [Note(0.0, 0.5, 60, 91), Note(0.5, 0.9, 64, 73)]

    decoded = midi_codec.decode(midi_codec.encode(Melody(source)))

    assert [(note.pitch, note.velocity) for note in decoded.notes] == [(60, 91), (64, 73)]
    assert [note.start for note in decoded.notes] == pytest.approx([0.0, 0.5])
    assert [note.end for note in decoded.notes] == pytest.approx([0.5, 0.9])


@pytest.mark.unit
@pytest.mark.req("US-04")
def test_codec_ignores_drum_instruments(midi_codec):
    """Checks that drum sounds are left out when reading an uploaded melody."""
    payload = make_midi_bytes([(0.0, 0.5, 60)], drum_notes=[(0.0, 0.5, 36)])

    assert [note.pitch for note in midi_codec.decode(payload).notes] == [60]


@pytest.mark.unit
@pytest.mark.req("US-06")
def test_numpy_renderer_produces_wav_data():
    """Checks that generated audio is returned as a readable sound file."""
    from accompaniment.midi import Melody, NumpyRenderer

    payload = PrettyMidiCodec().encode(Melody([Note(0.0, 0.08, 60)]))
    rendered = NumpyRenderer(sample_rate=8000).render(payload)

    assert rendered.success
    assert rendered.audio_data[:4] == b"RIFF"
    assert rendered.backend == "numpy"


@pytest.mark.unit
@pytest.mark.req("US-06")
def test_render_wav_writes_readable_numpy_audio(tmp_path):
    """Checks that saved audio uses the requested playback rate and contains sound."""
    midi = pretty_midi.PrettyMIDI()
    instrument = pretty_midi.Instrument(program=0)
    instrument.notes.append(pretty_midi.Note(80, 60, 0.0, 0.08))
    midi.instruments.append(instrument)
    output = tmp_path / "audio.wav"

    result = render_wav(midi, str(output), sr=8000, backend="numpy")

    assert result.success
    sample_rate, samples = wavfile.read(io.BytesIO(output.read_bytes()))
    assert sample_rate == 8000
    assert samples.size > 0


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_balance_changes_velocity_without_mutating_source():
    """Checks that melody and accompaniment volumes are balanced without changing the original music."""
    midi = pretty_midi.PrettyMIDI()
    instrument = pretty_midi.Instrument(program=0)
    instrument.notes.extend([
        pretty_midi.Note(50, 60, 0.0, 0.5),
        pretty_midi.Note(100, 48, 0.1, 0.4),
    ])
    midi.instruments.append(instrument)

    balanced, report = balance_melody_accompaniment(midi, [(0.0, 0.5, 60)])

    assert [note.velocity for note in instrument.notes] == [50, 100]
    assert [note.velocity for note in balanced.instruments[0].notes] == [80, 55]
    assert report["melody_notes_matched"] == 1
    assert [(n.start, n.end, n.pitch) for n in balanced.instruments[0].notes] == [
        (n.start, n.end, n.pitch) for n in instrument.notes
    ]


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_balance_uses_closest_one_to_one_note_match():
    """Checks that each melody note is matched to only its closest counterpart when balancing volume."""
    midi = pretty_midi.PrettyMIDI()
    instrument = pretty_midi.Instrument(program=0)
    instrument.notes.extend([
        pretty_midi.Note(70, 60, 0.02, 0.52),
        pretty_midi.Note(70, 60, 0.005, 0.505),
    ])
    midi.instruments.append(instrument)

    balanced, report = balance_melody_accompaniment(midi, [(0.0, 0.5, 60)])

    assert [note.velocity for note in balanced.instruments[0].notes] == [38, 80]
    assert report["melody_notes_matched"] == 1


@pytest.mark.unit
@pytest.mark.req("US-07")
@pytest.mark.parametrize(
    "kwargs",
    [
        {"melody_velocity": 0},
        {"melody_velocity": 128},
        {"accompaniment_gain": -0.1},
        {"accompaniment_gain": 1.1},
        {"onset_tolerance_sec": -0.01},
        {"duration_tolerance_sec": float("inf")},
    ],
)
def test_balance_rejects_invalid_parameters(kwargs):
    """Checks that invalid sound balancing settings are rejected."""
    with pytest.raises(ValueError):
        balance_melody_accompaniment(pretty_midi.PrettyMIDI(), [], **kwargs)


@pytest.mark.unit
@pytest.mark.req("US-06")
@pytest.mark.parametrize("backend,sr", [("unknown", 8000), ("numpy", 0)])
def test_render_wav_rejects_invalid_backend_or_sample_rate(backend, sr):
    """Checks that unsupported audio settings are rejected before sound is saved."""
    with pytest.raises(ValueError):
        render_wav(pretty_midi.PrettyMIDI(), "unused.wav", sr=sr, backend=backend)