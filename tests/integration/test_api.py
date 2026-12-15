import time

import pytest

from accompaniment.midi import MAX_UPLOAD_BYTES, Melody, Note, NumpyRenderer, Style
from conftest import BlockingGenerator, make_midi_bytes


def wait_for_job(client, job_id):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200
        job = response.json()
        if job["status"] in {"completed", "failed"}:
            return job
        time.sleep(0.01)
    raise AssertionError(f"job {job_id} did not finish before deadline")


def upload(client, payload=None, style="baroque", headers=None):
    return client.post(
        f"/api/jobs?style={style}",
        content=payload if payload is not None else make_midi_bytes([(0.0, 0.5, 60)]),
        headers=headers or {"X-Upload-Filename": "melody.mid"},
    )


@pytest.mark.integration
@pytest.mark.req("US-03")
@pytest.mark.parametrize("mode,demo_ready", [("real", None), ("demo", True), ("demo", False)])
def test_api_health_reports_service_mode(client_factory, mode, demo_ready):
    """Checks that the health page reports the selected service mode and demo availability."""
    with client_factory(mode=mode, demo_ready=demo_ready) as (client, _jobs):
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "mode": mode, "demo_ready": demo_ready}


@pytest.mark.integration
@pytest.mark.req("US-01", "US-05")
def test_api_create_job_returns_accepted_status(client):
    """Checks that a valid music upload is accepted and placed in the waiting line."""
    response = upload(client)

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert response.json()["filename"] == "melody.mid"


@pytest.mark.integration
@pytest.mark.req("US-04")
def test_api_rejects_bad_style(client):
    """Checks that a request using an unsupported music style is rejected clearly."""
    response = upload(client, style="classical")

    assert response.status_code == 400
    assert "Baroque or Romantic" in response.json()["error"]


@pytest.mark.integration
@pytest.mark.req("US-04")
def test_api_rejects_empty_upload(client):
    """Checks that an empty music upload is rejected."""
    response = upload(client, payload=b"")

    assert response.status_code == 400


@pytest.mark.integration
@pytest.mark.req("US-04")
def test_api_rejects_content_length_mismatch(client):
    """Checks that an upload is rejected when its stated size does not match the data received."""
    response = upload(client, payload=b"abc", headers={"Content-Length": "8", "X-Upload-Filename": "x.mid"})

    assert response.status_code == 400
    assert "ended before all bytes" in response.json()["error"]


@pytest.mark.integration
@pytest.mark.req("US-04")
def test_api_rejects_unparsable_midi(client):
    """Checks that a file that cannot be read as music is rejected with a clear error."""
    response = upload(client, payload=b"not a midi file")

    assert response.status_code == 400
    assert "could not be parsed" in response.json()["error"]


@pytest.mark.integration
@pytest.mark.req("US-04")
def test_api_rejects_upload_over_byte_limit(client):
    """Checks that uploads larger than the allowed file size are refused."""
    response = upload(
        client,
        payload=b"x",
        headers={"Content-Length": str(MAX_UPLOAD_BYTES + 1), "X-Upload-Filename": "large.mid"},
    )

    assert response.status_code == 413


@pytest.mark.integration
@pytest.mark.req("US-10")
def test_api_rejects_job_when_queue_is_full(client_factory):
    """Checks that the service refuses another request when its waiting line is full."""
    generator = BlockingGenerator()
    payload = make_midi_bytes([(0.0, 0.5, 60)])
    with client_factory(generator=generator, queue_size=1) as (client, _jobs):
        try:
            assert upload(client, payload).status_code == 202
            assert generator.started.wait(timeout=1)
            assert upload(client, payload).status_code == 202
            response = upload(client, payload)
            assert response.status_code == 429
            assert "queue is full" in response.json()["error"]
        finally:
            generator.release.set()


@pytest.mark.integration
@pytest.mark.req("US-05", "US-09")
@pytest.mark.parametrize(
    "path",
    ["/api/jobs/unknown", "/api/jobs/unknown/midi", "/api/jobs/unknown/wav", "/api/previews/unknown"],
)
def test_api_returns_not_found_for_unknown_resources(client, path):
    """Checks that requests for unknown music, audio, or previews return a not-found response."""
    assert client.get(path).status_code == 404


@pytest.mark.integration
@pytest.mark.req("US-09")
@pytest.mark.parametrize("suffix", ["midi", "wav"])
def test_api_returns_conflict_for_unfinished_result(client_factory, suffix):
    """Checks that music or audio cannot be downloaded before a request is finished."""
    generator = BlockingGenerator()
    payload = make_midi_bytes([(0.0, 0.5, 60)])
    with client_factory(generator=generator) as (client, _jobs):
        try:
            submitted = upload(client, payload).json()
            assert generator.started.wait(timeout=1)
            assert client.get(f"/api/jobs/{submitted['id']}/{suffix}").status_code == 409
        finally:
            generator.release.set()


@pytest.mark.integration
@pytest.mark.req("US-09")
def test_api_downloads_completed_midi_and_wav(client):
    """Checks that finished music and audio can be downloaded with the expected names and contents."""
    submitted = upload(client).json()
    job = wait_for_job(client, submitted["id"])

    midi_response = client.get(job["midi_url"])
    wav_response = client.get(job["wav_url"])
    assert midi_response.status_code == wav_response.status_code == 200
    assert midi_response.headers["content-disposition"] == (
        f"attachment; filename=\"{job['id']}-baroque.mid\""
    )
    assert wav_response.headers["content-disposition"] == (
        f"inline; filename=\"{job['id']}-baroque.wav\""
    )
    assert midi_response.content.startswith(b"MThd")
    assert wav_response.content == b"RIFFfakeWAVE"


@pytest.mark.integration
@pytest.mark.req("US-09")
def test_api_supports_valid_and_invalid_byte_ranges(client):
    """Checks that part of a finished music file can be requested and invalid ranges are refused."""
    submitted = upload(client).json()
    job = wait_for_job(client, submitted["id"])
    url = job["midi_url"]

    partial = client.get(url, headers={"Range": "bytes=0-3"})
    invalid = client.get(url, headers={"Range": "bytes=999999-"})
    assert partial.status_code == 206
    assert len(partial.content) == 4
    assert invalid.status_code == 416


@pytest.mark.integration
@pytest.mark.req("US-06")
def test_api_renders_and_serves_input_preview(client_factory):
    """Checks that an uploaded melody preview can be prepared and played."""
    payload = make_midi_bytes([(0.0, 0.08, 60)])
    with client_factory(renderer=NumpyRenderer(sample_rate=8000)) as (client, _jobs):
        submitted = client.post("/api/previews", content=payload, headers={"X-Upload-Filename": "input.mid"})
        assert submitted.status_code == 202
        preview_id = submitted.json()["id"]
        deadline = time.monotonic() + 3
        preview = submitted.json()
        while time.monotonic() < deadline:
            preview = client.get(f"/api/previews/{preview_id}").json()
            if preview["status"] in {"ready", "failed"}:
                break
            time.sleep(0.01)
        assert preview["status"] == "ready"
        audio = client.get(preview["wav_url"])
        assert audio.status_code == 200
        assert audio.content.startswith(b"RIFF")