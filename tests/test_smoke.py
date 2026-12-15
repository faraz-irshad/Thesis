import json

import pytest

from accompaniment.midi import Melody, Note, NumpyRenderer, PrettyMidiCodec, Style
from accompaniment.neural import ReplayGenerator, _melody_key
from conftest import make_midi_bytes


@pytest.mark.integration
@pytest.mark.req("US-03", "US-09", "US-21")
@pytest.mark.parametrize("style", ["baroque", "romantic"])
def test_demo_api_journey_completes_and_downloads_both_formats(
    tmp_path, client_factory, style
):
    """Checks that a demo request creates finished music and audio that can both be downloaded."""
    input_notes = [Note(0.0, 0.5, 60), Note(0.5, 1.0, 64)]
    payload = make_midi_bytes(input_notes)
    codec = PrettyMidiCodec()
    normalized_melody = codec.decode(payload)
    output_notes = [*normalized_melody.notes, Note(0.1, 0.3, 48)]
    output_name = f"{style}.mid"
    (tmp_path / output_name).write_bytes(codec.encode(Melody(output_notes)))
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                _melody_key(normalized_melody): {
                    style: {"output_midi": output_name},
                }
            }
        ),
        encoding="utf-8",
    )

    with client_factory(
        generator=ReplayGenerator(tmp_path),
        renderer=NumpyRenderer(sample_rate=8000),
        mode="demo",
        demo_ready=True,
    ) as (client, _jobs):
        submitted = client.post(
            f"/api/jobs?style={style}",
            content=payload,
            headers={"X-Upload-Filename": "smoke.mid"},
        )
        assert submitted.status_code == 202
        job_id = submitted.json()["id"]
        deadline = __import__("time").monotonic() + 3
        job = submitted.json()
        while __import__("time").monotonic() < deadline:
            job = client.get(f"/api/jobs/{job_id}").json()
            if job["status"] in {"completed", "failed"}:
                break
            __import__("time").sleep(0.01)

        assert job["status"] == "completed"
        assert job["accompaniment_notes"] > 0
        assert job["audio_status"] == "ready"
        assert client.get(job["midi_url"]).content.startswith(b"MThd")
        assert client.get(job["wav_url"]).content.startswith(b"RIFF")
