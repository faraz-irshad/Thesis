import pytest

from accompaniment.midi import Melody, Note, ValidationService


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_accepts_preserved_melody_with_added_note(melody):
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
    melody = Melody([expected])
    report = ValidationService().validate(melody, [generated, Note(0.1, 0.2, 48)])
    assert report.melody_notes_preserved == 1
    assert report.is_valid


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_rejects_onset_beyond_tolerance():
    melody = Melody([Note(0.0, 0.5, 60)])
    report = ValidationService().validate(
        melody, [Note(0.025001, 0.5, 60), Note(0.1, 0.2, 48)]
    )
    assert report.melody_notes_preserved == 0
    assert not report.is_valid


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_rejects_duration_beyond_tolerance():
    melody = Melody([Note(0.0, 0.5, 60)])
    report = ValidationService().validate(
        melody, [Note(0.0, 0.550001, 60), Note(0.1, 0.2, 48)]
    )
    assert report.melody_notes_preserved == 0
    assert not report.is_valid


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_requires_equal_pitch():
    melody = Melody([Note(0.0, 0.5, 60)])
    report = ValidationService().validate(
        melody, [Note(0.0, 0.5, 61), Note(0.1, 0.2, 48)]
    )
    assert report.melody_notes_preserved == 0


@pytest.mark.unit
@pytest.mark.req("US-07")
def test_validation_matches_duplicate_notes_one_to_one():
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
    melody = Melody([Note(0.0, 0.5, 60)])
    farther, closer, added = Note(0.02, 0.54, 60), Note(0.01, 0.52, 60), Note(0.1, 0.2, 48)
    _report, accompaniment = ValidationService().validate_and_partition(
        melody, [farther, closer, added]
    )
    assert accompaniment.notes == [farther, added]


@pytest.mark.unit
@pytest.mark.req("US-08")
def test_validation_reports_missing_melody_notes():
    melody = Melody([Note(0.0, 0.5, 60), Note(0.5, 1.0, 64)])
    report = ValidationService().validate(melody, [Note(0.0, 0.5, 60), Note(0.1, 0.2, 48)])
    assert report.reasons == ["Only 1 of 2 melody notes were preserved."]


@pytest.mark.unit
@pytest.mark.req("US-08")
def test_validation_rejects_output_without_added_notes():
    melody = Melody([Note(0.0, 0.5, 60)])
    report = ValidationService().validate(melody, list(melody.notes))
    assert not report.is_valid
    assert report.reasons == ["No additional accompaniment notes were produced."]


@pytest.mark.unit
@pytest.mark.req("US-08")
def test_validation_reports_both_failure_reasons():
    report = ValidationService().validate(Melody([Note(0.0, 0.5, 60)]), [])
    assert report.reasons == [
        "Only 0 of 1 melody notes were preserved.",
        "No additional accompaniment notes were produced.",
    ]