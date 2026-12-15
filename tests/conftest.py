from __future__ import annotations

import io
import random
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pretty_midi
import pytest
from fastapi.testclient import TestClient

from accompaniment import api
from accompaniment.midi import (
    AudioRenderOutcome,
    Melody,
    Note,
    PrettyMidiCodec,
    UploadService,
    ValidationService,
)


def make_midi_bytes(
    notes: list[Note] | list[tuple[float, float, int]],
    *,
    drum_notes: list[tuple[float, float, int]] | None = None,
) -> bytes:
    midi = pretty_midi.PrettyMIDI()
    instrument = pretty_midi.Instrument(program=0)
    for note in notes:
        start, end, pitch = (note.start, note.end, note.pitch) if isinstance(note, Note) else note
        instrument.notes.append(pretty_midi.Note(velocity=80, pitch=pitch, start=start, end=end))
    midi.instruments.append(instrument)
    if drum_notes:
        drums = pretty_midi.Instrument(program=0, is_drum=True)
        for start, end, pitch in drum_notes:
            drums.notes.append(pretty_midi.Note(velocity=80, pitch=pitch, start=start, end=end))
        midi.instruments.append(drums)
    buffer = io.BytesIO()
    midi.write(buffer)
    return buffer.getvalue()


class FakeGenerator:
    def __init__(self, extra_notes: list[Note] | None = None) -> None:
        self.extra_notes = extra_notes

    def generate(self, melody: Melody, style) -> list[Note]:
        del style
        if self.extra_notes is not None:
            return [*melody.notes, *self.extra_notes]
        used_pitches = {note.pitch for note in melody.notes}
        pitch = next((candidate for candidate in range(128) if candidate not in used_pitches), 0)
        end = melody.endpoint
        return [*melody.notes, Note(max(0.0, end - 0.2), end, pitch)]


class EchoGenerator:
    def generate(self, melody: Melody, style) -> list[Note]:
        del style
        return list(melody.notes)


class FailingGenerator:
    def generate(self, melody: Melody, style) -> list[Note]:
        del melody, style
        raise RuntimeError("generator boom")


class BlockingGenerator(FakeGenerator):
    def __init__(self) -> None:
        import threading

        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def generate(self, melody: Melody, style) -> list[Note]:
        self.started.set()
        if not self.release.wait(timeout=3):
            raise TimeoutError("blocking generator was not released")
        return super().generate(melody, style)


class FailingRenderer:
    def render(self, midi_data: bytes) -> AudioRenderOutcome:
        del midi_data
        return AudioRenderOutcome(False, "fake", "none", "render boom", None)


class MemoryRenderer:
    def render(self, midi_data: bytes) -> AudioRenderOutcome:
        del midi_data
        return AudioRenderOutcome(True, "fake", "none", "", b"RIFFfakeWAVE")


@pytest.fixture
def melody() -> Melody:
    return Melody([Note(0.0, 0.5, 60), Note(0.5, 1.0, 64)])


@pytest.fixture
def midi_codec() -> PrettyMidiCodec:
    return PrettyMidiCodec()


@pytest.fixture
def client_factory(monkeypatch: pytest.MonkeyPatch):
    @contextmanager
    def build(
        generator=None,
        renderer=None,
        *,
        mode: str = "real",
        demo_ready: bool | None = None,
        queue_size: int = 3,
    ) -> Iterator[tuple[TestClient, api.JobService]]:
        codec = PrettyMidiCodec()
        generation = api.GenerationService(
            generator or FakeGenerator(), ValidationService(), codec, renderer or MemoryRenderer()
        )
        jobs = api.JobService(generation, UploadService(codec), mode, demo_ready, queue_size=queue_size)
        monkeypatch.setattr(api, "_create_job_service", lambda: jobs)
        with TestClient(api.create_app()) as test_client:
            yield test_client, jobs

    return build


@pytest.fixture
def client(client_factory):
    with client_factory() as (test_client, _jobs):
        yield test_client


_KNOWN_REQUIREMENTS = {f"US-{number:02d}" for number in range(1, 22)}
_TEST_DESCRIPTIONS: dict[str, str] = {}
_TEST_REPORTS: dict[str, list[pytest.TestReport]] = {}
_CONFIG: pytest.Config | None = None


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    del exitstatus
    test_root = Path(__file__).parent
    trace: dict[str, list[str]] = {}
    for item in session.items:
        marker = item.get_closest_marker("req")
        if marker is not None:
            for requirement in marker.args:
                trace.setdefault(str(requirement), []).append(item.nodeid)
    source_roots = [
        test_root,
        test_root.parent / "web" / "src" / "test",
        test_root.parent / "web" / "e2e",
    ]
    source_files = [
        source_file
        for source_root in source_roots
        for pattern in ("*.test.ts", "*.test.tsx", "*.spec.ts")
        for source_file in source_root.rglob(pattern)
    ]
    for source_file in source_files:
        active_requirements: list[str] = []
        for line in source_file.read_text(encoding="utf-8").splitlines():
            requirement_match = re.search(
                r"//\s*@req\s+([A-Z]+-\d+(?:,[A-Z]+-\d+)*)", line
            )
            if requirement_match:
                active_requirements = requirement_match.group(1).split(",")
            test_match = re.search(
                r"(?:it|test)\(\s*['\"]([^'\"]+)|\]\)\(\s*['\"]([^'\"]+)",
                line,
            )
            if test_match:
                title = test_match.group(1) or test_match.group(2)
                nodeid = f"{source_file.relative_to(test_root.parent)}::{title}"
                for requirement in active_requirements:
                    trace.setdefault(requirement, []).append(nodeid)
                active_requirements = []
    rows = ["# Test Traceability", "", "Requirement ID -> tests", ""]
    for requirement in sorted(trace):
        rows.append(f"- `{requirement}`")
        rows.extend(f"  - `{nodeid}`" for nodeid in sorted(set(trace[requirement])))
    rows.extend(["", "Requirement IDs with no test", ""])
    uncovered = sorted(_KNOWN_REQUIREMENTS - trace.keys())
    rows.extend(f"- `{requirement}`" for requirement in uncovered)
    if not uncovered:
        rows.append("- None")
    (test_root / "TRACEABILITY.md").write_text("\n".join(rows) + "\n", encoding="utf-8")


def pytest_configure(config: pytest.Config) -> None:
    global _CONFIG
    _CONFIG = config
    config.addinivalue_line("markers", "unit: isolated unit test")
    config.addinivalue_line("markers", "component: component-level test")
    config.addinivalue_line("markers", "integration: integration test")
    config.addinivalue_line("markers", "structure: repository structure test")
    config.addinivalue_line("markers", "req(*ids): requirement or story IDs verified")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    random.Random(42).shuffle(items)
    _TEST_DESCRIPTIONS.update(
        {
            item.nodeid: (getattr(item.obj, "__doc__", None) or "").strip()
            for item in items
        }
    )


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    reports = _TEST_REPORTS.setdefault(report.nodeid, [])
    reports.append(report)
    if report.when != "teardown":
        return

    if any(phase.failed for phase in reports):
        outcome = "FAIL"
    elif any(phase.skipped for phase in reports):
        outcome = "SKIP"
    else:
        outcome = "PASS"
    description = _TEST_DESCRIPTIONS.get(report.nodeid) or "NO DESCRIPTION"
    line = f"{outcome}  {report.nodeid}  {description}"
    terminal_reporter = (
        _CONFIG.pluginmanager.getplugin("terminalreporter") if _CONFIG else None
    )
    if terminal_reporter is None:
        print(line)
    else:
        terminal_reporter.write_line("")
        terminal_reporter.write_line(line)
    del _TEST_REPORTS[report.nodeid]