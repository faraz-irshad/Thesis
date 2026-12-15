import { MantineProvider } from '@mantine/core';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { server } from './setup';
import { useFlowStore } from '../store';
import { ErrorPage, ResultPage, UploadPage } from '../pages';

const audioHarness = vi.hoisted(() => ({ paused: [] as string[] }));

vi.mock('../components', () => ({
  AudioPlayerCard: ({ title, onPlay }: { title: string; onPlay?: (audio: HTMLAudioElement) => void }) => {
    const audio = { pause: () => audioHarness.paused.push(title) };
    return <button onClick={() => onPlay?.(audio as unknown as HTMLAudioElement)}>Play {title}</button>;
  },
}));

const job = (overrides: Record<string, unknown> = {}) => ({
  id: 'job-1',
  filename: 'melody.mid',
  style: 'baroque',
  status: 'queued',
  message: 'Queued for generation.',
  input_note_count: 2,
  input_duration_seconds: 1,
  audio_status: 'pending',
  audio_error: null,
  total_output_notes: null,
  melody_notes_matched: null,
  accompaniment_notes: null,
  error: null,
  ...overrides,
});

const preview = {
  id: 'preview-1', filename: 'melody.mid', status: 'ready',
  input_note_count: 2, input_duration_seconds: 1, error: null,
  wav_url: '/api/previews/preview-1/wav',
};

function renderPage(element: React.ReactNode) {
  return render(<MantineProvider>{element}</MantineProvider>);
}

function resetStore() {
  useFlowStore.getState().newMelody();
}

function fileWithSize(name: string, size: number): File {
  return Object.defineProperty(new File(['x'], name), 'size', { value: size }) as File;
}

function installSubmissionHandlers(statusJob = job()) {
  server.use(
    http.post('http://localhost/api/previews', () => HttpResponse.json(preview, { status: 202 })),
    http.post('http://localhost/api/jobs', () => HttpResponse.json(statusJob, { status: 202 })),
  );
}

afterEach(() => resetStore());

describe('flow store', () => {
  // @req US-05
  it('Checks that an accepted music request opens the progress page.', async () => {
    installSubmissionHandlers();
    useFlowStore.setState({ file: new File(['midi'], 'melody.mid') });

    await useFlowStore.getState().generate();

    expect(useFlowStore.getState().phase).toBe('status');
    expect(useFlowStore.getState().job?.id).toBe('job-1');
  });

  // @req US-05
  it('Checks that a finished music request opens the results page.', async () => {
    vi.useFakeTimers();
    installSubmissionHandlers();
    server.use(
      http.get('http://localhost/api/jobs/job-1', () => HttpResponse.json(job({
        status: 'completed', audio_status: 'ready', accompaniment_notes: 3,
      }))),
    );
    useFlowStore.setState({ file: new File(['midi'], 'melody.mid') });
    await useFlowStore.getState().generate();

    await vi.advanceTimersByTimeAsync(1000);

    expect(useFlowStore.getState().phase).toBe('result');
  });

  // @req US-10
  it('Checks that repeated service failures become a connection warning.', async () => {
    vi.useFakeTimers();
    installSubmissionHandlers();
    server.use(http.get('http://localhost/api/jobs/job-1', () => HttpResponse.json(
      { error: 'temporary outage' }, { status: 503 },
    )));
    useFlowStore.setState({ file: new File(['midi'], 'melody.mid') });
    await useFlowStore.getState().generate();

    await vi.advanceTimersByTimeAsync(8000);

    expect(useFlowStore.getState().error?.kind).toBe('connection');
    expect(useFlowStore.getState().error?.title).toBe('Connection lost');
  });

  // @req US-10
  it('Checks that a missing music request is reported as unavailable.', async () => {
    vi.useFakeTimers();
    installSubmissionHandlers();
    server.use(http.get('http://localhost/api/jobs/job-1', () => HttpResponse.json(
      { error: 'missing' }, { status: 404 },
    )));
    useFlowStore.setState({ file: new File(['midi'], 'melody.mid') });
    await useFlowStore.getState().generate();
    await vi.advanceTimersByTimeAsync(1000);

    expect(useFlowStore.getState().error?.kind).toBe('job_failed');
    expect(useFlowStore.getState().error?.title).toBe('Generation job unavailable');
  });

  // @req US-08
  it('Checks that a finished request with no added music is treated as a failure.', async () => {
    vi.useFakeTimers();
    installSubmissionHandlers();
    server.use(http.get('http://localhost/api/jobs/job-1', () => HttpResponse.json(job({
      status: 'completed', audio_status: 'ready', accompaniment_notes: 0,
    }))));
    useFlowStore.setState({ file: new File(['midi'], 'melody.mid') });
    await useFlowStore.getState().generate();
    await vi.advanceTimersByTimeAsync(1000);

    expect(useFlowStore.getState().error?.kind).toBe('no_accompaniment');
  });

  // @req US-09
  it('Checks that an audio problem still leaves the music download available.', async () => {
    vi.useFakeTimers();
    installSubmissionHandlers();
    server.use(http.get('http://localhost/api/jobs/job-1', () => HttpResponse.json(job({
      status: 'completed', audio_status: 'failed', accompaniment_notes: 3,
      audio_error: 'render offline', midi_url: '/api/jobs/job-1/midi',
    }))));
    useFlowStore.setState({ file: new File(['midi'], 'melody.mid') });
    await useFlowStore.getState().generate();
    await vi.advanceTimersByTimeAsync(1000);

    expect(useFlowStore.getState().error?.kind).toBe('render_failed');
    expect(useFlowStore.getState().error?.midiUrl).toBe('/api/jobs/job-1/midi');
  });

  // @req US-11,US-12
  it('Checks that retrying, starting over, and closing update the setup as expected.', () => {
    const file = new File(['midi'], 'melody.mid');
    useFlowStore.setState({ file, style: 'romantic', phase: 'error', error: {
      kind: 'connection', title: 'lost', reason: 'offline',
    } });
    useFlowStore.getState().tryAgain();
    expect(useFlowStore.getState()).toMatchObject({ phase: 'upload', file, style: 'romantic', error: null });

    useFlowStore.setState({ phase: 'result', job: job() as never });
    useFlowStore.getState().newMelody();
    expect(useFlowStore.getState()).toMatchObject({ phase: 'upload', file: null, style: 'baroque', job: null });

    const closeSpy = vi.spyOn(window, 'close').mockImplementation(() => undefined);
    useFlowStore.setState({ file, style: 'romantic', health: { available: true } });
    useFlowStore.getState().closeApp();
    expect(useFlowStore.getState()).toMatchObject({ phase: 'closed', file: null, style: 'baroque', health: { available: null } });
    expect(closeSpy).toHaveBeenCalledOnce();
  });
});

describe('pages', () => {
  // @req US-03
  it('Checks that music creation is only available when a file and service are ready.', () => {
    renderPage(<UploadPage />);
    const generate = screen.getByRole('button', { name: 'Generate piano accompaniment' });
    expect(generate).toBeDisabled();

    act(() => useFlowStore.setState({ file: new File(['midi'], 'melody.mid'), health: { available: true, mode: 'demo', demoReady: true } }));
    expect(generate).toBeEnabled();
    act(() => useFlowStore.setState({ health: { available: false } }));
    expect(generate).toBeDisabled();
    act(() => useFlowStore.setState({ health: { available: true, mode: 'demo', demoReady: false } }));
    expect(generate).toBeDisabled();
  });

  // @req US-04
  it.each([
    ['unsupported extension', new File(['x'], 'melody.wav')],
    ['oversized file', fileWithSize('melody.mid', 20 * 1024 * 1024 + 1)],
  ])('Checks that invalid uploads are rejected: %s.', async (_condition, file) => {
    useFlowStore.setState({ file, health: { available: true } });
    renderPage(<UploadPage />);
    fireEvent.click(screen.getByRole('button', { name: 'Generate piano accompaniment' }));
    await waitFor(() => expect(useFlowStore.getState().phase).toBe('error'));
    expect(useFlowStore.getState().error?.kind).toBe('invalid_file');
  });

  // @req US-14
  it('Checks that arrow keys move the selected music style.', () => {
    renderPage(<UploadPage />);
    const baroque = screen.getByRole('radio', { name: /Baroque/ });
    fireEvent.keyDown(baroque, { key: 'ArrowRight' });

    expect(screen.getByRole('radio', { name: /Romantic/ })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('radio', { name: /Romantic/ })).toHaveFocus();
  });

  // @req US-06
  it('Checks that playing one sound pauses the other.', () => {
    audioHarness.paused.length = 0;
    useFlowStore.setState({ job: job({
      status: 'completed', wav_url: '/out.wav', midi_url: '/out.mid',
      accompaniment_notes: 1, total_output_notes: 3, melody_notes_matched: 2,
    }) as never, preview: { ...preview, wav_url: '/input.wav' } as never });
    renderPage(<ResultPage />);
    fireEvent.click(screen.getByRole('button', { name: 'Play Input melody' }));
    fireEvent.click(screen.getByRole('button', { name: 'Play AI Baroque accompaniment' }));

    expect(audioHarness.paused).toEqual(['Input melody']);
  });

  // @req US-10,US-09
  it('Checks that an audio problem explains itself and still offers the music file.', () => {
    useFlowStore.setState({ error: {
      kind: 'render_failed', title: 'Audio rendering failed', reason: 'renderer offline',
      midiUrl: '/api/jobs/job-1/midi',
    } });
    renderPage(<ErrorPage />);

    expect(screen.getByText('The MIDI output is available even though audio could not be rendered.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Download MIDI anyway' })).toHaveAttribute('href', '/api/jobs/job-1/midi');
  });
});