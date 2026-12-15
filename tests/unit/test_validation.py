import pytest

from accompaniment.midi import Melody, Note, ValidationService


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_accepts_preserved_melody_with_added_note(melody):
    """Checks that music is accepted when every melody note is kept and accompaniment is added."""
    report, accompaniment = ValidationService().validate_and_partition(
        melody, [*melody.notes, Note(0.1, 0.3, 48)]
    )
    assert report.is_valid
    assert report.melody_notes_preserved == 2
    assert accompaniment.notes == [Note(0.1, 0.3, 48)]


@pytest.mark.unit
@pytest.mark.req("US-07")
@pytest.mark.parametrize(
    "expected,generated",
    [
        (Note(0.0, 0.5, 60), Note(0.025, 0.525, 60)),
        (Note(0.0, 0.1, 60), Note(0.0, 0.15, 60)),
    ],
)
def test_validation_accepts_tolerance_boundaries(expected, generated):
    """Checks that melody notes within allowed timing differences are accepted with added accompaniment."""
    melody = Melody([expected])
    report = ValidationService().validate(melody, [generated, Note(0.1, 0.2, 48)])
    assert report.melody_notes_preserved == 1
    assert report.is_valid


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_rejects_onset_beyond_tolerance():
    """Checks that music is rejected when a melody note starts too far from its original time."""
    melody = Melody([Note(0.0, 0.5, 60)])
    report = ValidationService().validate(
        melody, [Note(0.025001, 0.5, 60), Note(0.1, 0.2, 48)]
    )
    assert report.melody_notes_preserved == 0
    assert not report.is_valid


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_rejects_duration_beyond_tolerance():
    """Checks that music is rejected when a melody note lasts too much longer than the original."""
    melody = Melody([Note(0.0, 0.5, 60)])
    report = ValidationService().validate(
        melody, [Note(0.0, 0.550001, 60), Note(0.1, 0.2, 48)]
    )
    assert report.melody_notes_preserved == 0
    assert not report.is_valid


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_requires_equal_pitch():
    """Checks that a melody note only counts as preserved when its pitch stays the same."""
    melody = Melody([Note(0.0, 0.5, 60)])
    report = ValidationService().validate(
        melody, [Note(0.0, 0.5, 61), Note(0.1, 0.2, 48)]
    )
    assert report.melody_notes_preserved == 0


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_matches_duplicate_notes_one_to_one():
    """Checks that one generated note cannot stand in for two identical melody notes."""
    melody = Melody([Note(0.0, 0.5, 60), Note(0.0, 0.5, 60)])
    report = ValidationService().validate(melody, [Note(0.0, 0.5, 60)])
    assert report.melody_notes_preserved == 1
    assert report.reasons == [
        "Only 1 of 2 melody notes were preserved.",
        "No additional accompaniment notes were produced.",
    ]


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_selects_closest_matching_candidate():
    """Checks that the closest matching melody note is kept when several notes could match."""
    melody = Melody([Note(0.0, 0.5, 60)])
    farther, closer, added = Note(0.02, 0.54, 60), Note(0.01, 0.52, 60), Note(0.1, 0.2, 48)
    _report, accompaniment = ValidationService().validate_and_partition(
        melody, [farther, closer, added]
    )
    assert accompaniment.notes == [farther, added]


@pytest.mark.unit
@pytest.mark.req("US-08")
def test_validation_reports_missing_melody_notes():
    """Checks that missing original melody notes are reported."""
    melody = Melody([Note(0.0, 0.5, 60), Note(0.5, 1.0, 64)])
    report = ValidationService().validate(melody, [Note(0.0, 0.5, 60), Note(0.1, 0.2, 48)])
    assert report.reasons == ["Only 1 of 2 melody notes were preserved."]


@pytest.mark.unit
@pytest.mark.req("US-08")
def test_validation_rejects_output_without_added_notes():
    """Checks that music is rejected when no accompaniment is added."""
    melody = Melody([Note(0.0, 0.5, 60)])
    report = ValidationService().validate(melody, list(melody.notes))
    assert not report.is_valid
    assert report.reasons == ["No additional accompaniment notes were produced."]


@pytest.mark.unit
@pytest.mark.req("US-08")
def test_validation_reports_both_failure_reasons():
    """Checks that missing melody notes and missing accompaniment are both reported."""
    report = ValidationService().validate(Melody([Note(0.0, 0.5, 60)]), [])
    assert report.reasons == [
        "Only 0 of 1 melody notes were preserved.",
        "No additional accompaniment notes were produced.",
    ]