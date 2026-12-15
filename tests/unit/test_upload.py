import pytest

from accompaniment.midi import (
    MAX_MELODY_NOTES,
    MAX_MELODY_SECONDS,
    MAX_UPLOAD_BYTES,
    Melody,
    Note,
    PrettyMidiCodec,
    UploadService,
    UploadValidationError,
)
from conftest import make_midi_bytes


class FixedCodec:
    def __init__(self, melody=None, error=None):
        self.melody = melody or Melody([Note(0.0, 0.5, 60)])
        self.error = error

    def decode(self, payload: bytes) -> Melody:
        del payload
        if self.error:
            raise self.error
        return self.melody


@pytest.mark.unit
@pytest.mark.req("US-01", "US-04")
@pytest.mark.parametrize(
    "filename,expected",
    [
        ("melody.mid", "melody.mid"),
        ("melody.MID", "melody.MID"),
        ("melody.MiDi", "melody.MiDi"),
        ("C:\\private/score.MIDI", "score.MIDI"),
        ("", "melody.mid"),
    ],
)
def test_upload_normalizes_filename_and_supported_extensions(filename, expected):
    """Checks that uploaded music names are cleaned up and accepted regardless of letter case."""
    assert UploadService(FixedCodec()).validate(b"midi", filename).filename == expected


@pytest.mark.unit
@pytest.mark.req("US-04")
@pytest.mark.parametrize("size,accepted", [(MAX_UPLOAD_BYTES, True), (MAX_UPLOAD_BYTES + 1, False)])
def test_upload_enforces_byte_limit(size, accepted):
    """Checks that uploads at the size limit are accepted and larger files are rejected."""
    payload = b"x" * size
    service = UploadService(FixedCodec())
    if accepted:
        assert service.validate(payload, "ok.mid").input_note_count == 1
    else:
        with pytest.raises(UploadValidationError, match="20 MiB"):
            service.validate(payload, "large.mid")


@pytest.mark.unit
@pytest.mark.req("US-04")
def test_upload_rejects_empty_payload():
    """Checks that an upload with no music is rejected with a clear error."""
    with pytest.raises(UploadValidationError, match="empty"):
        UploadService(FixedCodec()).validate(b"", "empty.mid")


@pytest.mark.unit
@pytest.mark.req("US-04")
def test_upload_rejects_invalid_midi_bytes():
    """Checks that damaged music files are rejected with a clear error."""
    payload = make_midi_bytes([(0.0, 0.5, 60)])[:-3]
    with pytest.raises(UploadValidationError, match="could not be parsed"):
        UploadService(PrettyMidiCodec()).validate(payload, "broken.mid")


@pytest.mark.unit
@pytest.mark.req("US-04")
def test_upload_rejects_unsupported_extension():
    """Checks that files without a supported music-file ending are rejected."""
    with pytest.raises(UploadValidationError, match=r"\.mid or \.midi"):
        UploadService(FixedCodec()).validate(b"midi", "score.wav")


@pytest.mark.unit
@pytest.mark.req("US-04")
def test_upload_ignores_drum_notes():
    """Checks that an upload containing only drum sounds is rejected as having no melody."""
    payload = make_midi_bytes([], drum_notes=[(0.0, 0.5, 36)])
    with pytest.raises(UploadValidationError, match="no non-drum"):
        UploadService(PrettyMidiCodec()).validate(payload, "drums.mid")


@pytest.mark.unit
@pytest.mark.req("US-04")
@pytest.mark.parametrize("duration,accepted", [(MAX_MELODY_SECONDS, True), (MAX_MELODY_SECONDS + 0.001, False)])
def test_upload_enforces_duration_limit(duration, accepted):
    """Checks that music within the duration limit is accepted and longer music is rejected."""
    service = UploadService(FixedCodec(Melody([Note(0.0, duration, 60)])))
    if accepted:
        assert service.validate(b"midi", "duration.mid").input_duration_seconds == duration
    else:
        with pytest.raises(UploadValidationError, match="90 seconds"):
            service.validate(b"midi", "duration.mid")


@pytest.mark.unit
@pytest.mark.req("US-04")
@pytest.mark.parametrize("count,accepted", [(MAX_MELODY_NOTES, True), (MAX_MELODY_NOTES + 1, False)])
def test_upload_enforces_note_count_limit(count, accepted):
    """Checks that music within the note limit is accepted and music with more notes is rejected."""
    service = UploadService(FixedCodec(Melody([Note(0.0, 0.001, 60)] * count)))
    if accepted:
        assert service.validate(b"midi", "notes.mid").input_note_count == count
    else:
        with pytest.raises(UploadValidationError, match="20,000 notes"):
            service.validate(b"midi", "notes.mid")