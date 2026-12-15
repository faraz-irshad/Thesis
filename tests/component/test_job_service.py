import time
from dataclasses import replace
from pathlib import Path

import pytest

from accompaniment import api
from accompaniment.config import Settings
from accompaniment.api import JobService
from accompaniment.midi import (
    InputPreview,
    GenerationQueueFullError,
    Melody,
    Note,
    PrettyMidiCodec,
    Style,
    UploadService,
    ValidationService,
)
from accompaniment.neural import GenerationService
from conftest import BlockingGenerator, EchoGenerator, FailingGenerator, FakeGenerator, MemoryRenderer


def make_service(generator=None, renderer=None, queue_size=3):
    codec = PrettyMidiCodec()
    service = GenerationService(
        generator or FakeGenerator(),
        ValidationService(),
        codec,
        renderer or MemoryRenderer(),
    )
    return JobService(service, UploadService(codec), "real", None, queue_size)


def wait_for_terminal(service, job_id):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        job = service.get(job_id)
        if job.status in {"completed", "failed"}:
            return job
        time.sleep(0.01)
    raise AssertionError(f"job {job_id} did not finish before deadline")


def wait_for_preview(service, preview_id):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        preview = service.get_preview(preview_id)
        if preview.status in {"ready", "failed"}:
            return preview
        time.sleep(0.01)
    raise AssertionError(f"preview {preview_id} did not finish before deadline")


@pytest.mark.component
@pytest.mark.req("US-05", "US-08")
def test_job_service_completes_valid_generation(melody):
    """Checks that a valid music request finishes successfully."""
    service = make_service()
    try:
        submitted = service.submit(melody, Style.BAROQUE, "melody.mid")
        completed = wait_for_terminal(service, submitted.job_id)
        assert completed.status == "completed"
        assert completed.result.validation.is_valid
    finally:
        service.close()


@pytest.mark.component
@pytest.mark.req("US-10")
def test_job_service_rejects_submission_when_queue_is_full(melody):
    """Checks that new music requests are refused when all available places are occupied."""
    generator = BlockingGenerator()
    service = make_service(generator, queue_size=1)
    try:
        service.submit(melody, Style.BAROQUE, "first.mid")
        assert generator.started.wait(timeout=1)
        service.submit(melody, Style.BAROQUE, "queued.mid")
        with pytest.raises(GenerationQueueFullError, match="queue is full"):
            service.submit(melody, Style.BAROQUE, "rejected.mid")
    finally:
        generator.release.set()
        service.close()


@pytest.mark.component
@pytest.mark.req("US-08", "US-10")
def test_job_service_records_generator_exception(melody):
    """Checks that a music creation failure is recorded as a failed request with a clear error."""
    service = make_service(FailingGenerator())
    try:
        submitted = service.submit(melody, Style.BAROQUE, "melody.mid")
        failed = wait_for_terminal(service, submitted.job_id)
        assert failed.status == "failed"
        assert failed.error == "RuntimeError: generator boom"
    finally:
        service.close()


@pytest.mark.component
@pytest.mark.req("US-06")
def test_job_service_renders_input_preview(melody):
    """Checks that a melody preview becomes ready and can be played."""
    service = make_service(EchoGenerator())
    try:
        request = InputPreview("preview-1", "melody.mid", melody, len(melody.notes), melody.endpoint)
        submitted = service.submit_preview(request)
        ready = wait_for_preview(service, submitted.preview_id)
        assert ready.status == "ready"
        assert service.get_preview_audio(ready.preview_id) == b"RIFFfakeWAVE"
    finally:
        service.close()


@pytest.mark.component
@pytest.mark.req("US-05")
def test_job_service_returns_independent_status_copies(melody):
    """Checks that changing a displayed request status does not change its actual status."""
    generator = BlockingGenerator()
    service = make_service(generator)
    try:
        submitted = service.submit(melody, Style.BAROQUE, "melody.mid")
        assert generator.started.wait(timeout=1)
        submitted.status = "failed"
        snapshot = service.get(submitted.job_id)
        assert snapshot.status == "running"
        snapshot.status = "completed"
        assert service.get(submitted.job_id).status == "running"
    finally:
        generator.release.set()
        service.close()


@pytest.mark.component
@pytest.mark.req("US-12")
def test_job_service_close_stops_worker(melody):
    """Checks that closing the music service stops its background work."""
    service = make_service()

    service.close()

    assert not service._worker.is_alive()


@pytest.mark.component
@pytest.mark.req("US-03")
@pytest.mark.parametrize("mode", ["real", "demo"])
def test_api_factory_builds_requested_mode_without_model_runtime(monkeypatch, mode, tmp_path):
    """Checks that the service starts in the selected mode and reports demo availability correctly."""
    config_path = Path(__file__).resolve().parents[2] / "config.yaml"
    settings = Settings.from_yaml(config_path)
    settings = replace(settings, rendering=replace(settings.rendering, backend="numpy"))
    monkeypatch.setattr(api.Settings, "from_yaml", lambda _path: settings)
    monkeypatch.setattr(api, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(api, "LocalLoraGenerator", lambda _settings: FakeGenerator())
    monkeypatch.setenv("ACCOMPANIMENT_MODE", mode)

    service = api._create_job_service()
    try:
        assert service.mode == mode
        assert service.demo_ready is (False if mode == "demo" else None)
    finally:
        service.close()