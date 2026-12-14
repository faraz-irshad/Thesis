# Style-Conditioned Piano Accompaniment

A local web application that turns a piano MIDI melody into a style-conditioned accompaniment. The project supports Baroque and Romantic styles, preserves the submitted melody in the generated MIDI, provides downloadable MIDI/WAV outputs, and includes an indexed demo mode that does not require the base language model or GPU.

The implementation has four main layers:

- a React + TypeScript interface for uploading MIDI files, selecting a style, and retrieving results;
- a FastAPI server with bounded asynchronous generation jobs and preview rendering;
- Python MIDI validation/codecs and Baroque/Romantic generation adapters;
- dataset preparation, training, batch generation, and evaluation pipelines.

## Demo quick start

Linux is the primary development environment; Node.js/npm and Python 3.10+ are required.

```bash
./run.sh demo
```

The script creates `.venv-inference`, installs the Python package, installs frontend dependencies, builds `web/dist` when needed, and starts the server at `http://127.0.0.1:8000`.

Demo mode (`ACCOMPANIMENT_MODE=demo`) uses the saved, manifest-verified MIDI examples in `data/demo/`. It does not load the Hugging Face base model or generate a new result dynamically. Upload the matching demo melody or use one of the bundled demo MIDI files to receive the indexed Baroque or Romantic result.

You can also start the server directly:

```bash
python3 -m venv .venv-inference
.venv-inference/bin/pip install -e .
cd web
npm install
npm run build
cd ..
ACCOMPANIMENT_MODE=demo .venv-inference/bin/uvicorn accompaniment.api:app --host 127.0.0.1 --port 8000
```

Run `npm run dev` from `web/` in a separate terminal for frontend development. The Vite development server does not replace the FastAPI API server.

## Real local inference

```bash
./run.sh real
```

Real mode loads the local LoRA adapters in `artifacts/adapter_baroque/final/` and `artifacts/adapter_romantic/final/`. It is a model-runtime mode, not the demo replay path.

A real-inference environment also needs:

- the declared ML dependencies: `pip install -e '.[ml]'`;
- compatible PyTorch and CUDA/GPU support when running on a GPU;
- the Anticipation package/API used by `src/accompaniment/neural.py`;
- access to the base model configured as `stanford-crfm/music-medium-800k` in `config.yaml`, unless it is already cached;
- a FluidSynth soundfont for WAV rendering, or the NumPy WAV fallback.

The package metadata does not include PyTorch or the Anticipation package itself, so install those runtime requirements for the machine where real inference or training will execute. Missing local adapters fail at generation time with a clear error.

## Rendering

`config.yaml` selects FluidSynth by default:

```yaml
rendering:
  backend: "fluidsynth"
  soundfont_path: null
  sample_rate: 44100
```

Set `soundfont_path` to a local `.sf2` or `.sf3` soundfont file. If no soundfont is available, switch `backend` to `numpy` for the built-in WAV renderer. The NumPy renderer is useful for development and tests; it is not intended to reproduce a particular soundfont instrument or mix.

MIDI uploads are validated as `.mid`/`.midi` files, limited to 20 MiB, 20,000 notes, and 90 seconds of duration. Drum instruments are ignored by the codec.

## HTTP API

All application endpoints are under `/api`.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Return server status and selected mode |
| `POST` | `/api/jobs?style=baroque` | Upload raw MIDI bytes and enqueue generation |
| `GET` | `/api/jobs/{id}` | Poll generation status |
| `GET` | `/api/jobs/{id}/midi` | Download the completed MIDI |
| `GET` | `/api/jobs/{id}/wav` | Stream the completed WAV, when rendering succeeded |
| `POST` | `/api/previews` | Upload MIDI bytes and enqueue input preview rendering |
| `GET` | `/api/previews/{id}` | Poll preview status |
| `GET` | `/api/previews/{id}/wav` | Stream the rendered input preview |

The generation queue allows three pending tasks. Status responses report preserved melody notes and newly added accompaniment notes separately, and the job remains available in memory while the server is running.

Example:

```bash
curl -fsS http://127.0.0.1:8000/api/health

curl -fsS -X POST \
  -H 'Content-Type: application/octet-stream' \
  -H 'X-Upload-Filename: melody.mid' \
  --data-binary @data/demo/melody_70e1704b.mid \
  'http://127.0.0.1:8000/api/jobs?style=baroque'
```

## Training and research pipeline

The `config.yaml` data and training paths are configured for a Colab/Google Drive layout. Review every path before running a pipeline outside that environment.

Install development and optional ML dependencies:

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev,ml]'
```

The packaged commands are:

```bash
accompaniment-data --config config.yaml
accompaniment-data --config config.yaml --test-melodies
accompaniment-train --config config.yaml --style baroque
accompaniment-train --config config.yaml --style romantic
accompaniment-generate --config config.yaml
accompaniment-evaluate --config config.yaml
accompaniment-evaluate --config config.yaml --nll
```

The data command first filters the MAESTRO dataset and writes `manifest.csv`; `--test-melodies` creates a test melody directory from that manifest plus bundled hand-written melodies. Training and generation require compatible MAESTRO caches/data, base-model access, PyTorch/CUDA, and the Anticipation runtime described above.

Training supports additional safety-oriented options:

```bash
accompaniment-train --config config.yaml --style baroque --dry_run
accompaniment-train --config config.yaml --style baroque --smoke-test
accompaniment-train --config config.yaml --style baroque --cache-only \
  --cache-selection /path/to/cache-selection.json
```

A new experiment name creates a separate adapter directory. Existing adapter directories are not overwritten by the training pipeline.

## Tests

Run the complete Python, frontend, build, and Playwright suite:

```bash
./test.sh
```

The test script uses `.venv-inference` or `.venv` when present and otherwise the `python3` on `PATH`. It requires Node.js/npm. Playwright must have a compatible browser available for the end-to-end suite.

Useful narrower commands:

```bash
pytest -q
npm --prefix web test
npm --prefix web run build
npm --prefix web run test:e2e
```

The end-to-end Playwright suite starts a local demo API through `tests/e2e/server.py`.

## Repository layout

```text
src/accompaniment/      Python package
  api.py                FastAPI app, jobs, and HTTP routes
  config.py             Typed YAML settings
  data.py               MAESTRO filtering and melody extraction
  generate.py           Batch generation and demo indexing
  layer_a.py            Rule-based/style-conditioned accompaniment layer
  midi.py               MIDI codec, validation, uploads, and rendering
  neural.py             LoRA and replay generation implementations
  train.py              Training and cache workflows
  evaluate.py           Evaluation and NLL computation

web/src/                React frontend
data/demo/              Indexed demo melodies and generated MIDI outputs
artifacts/              Bundled LoRA adapter weights and manifest
config.yaml             Data, model, training, generation, and rendering settings
tests/                  Python unit/component/integration/e2e tests
```

## Configuration notes

The checked-in `config.yaml` stores both normal project settings and Colab-specific paths. In particular:

- `data.maestro_csv`, `data.maestro_midi_dir`, `data.output_dir`, and `training.drive_dir` are external or Colab paths;
- `generation.output_dir` and `evaluation.results_dir` isolate pipeline outputs;
- `training.experiment_name` determines the new experiment/adapter location;
- `rendering.balance_melody_accompaniment` enables optional balanced WAV derivatives;
- `rendering.soundfont_path` must be set for reliable FluidSynth rendering.

## License

No license file is currently included in this repository. Add one before redistributing or publishing the project.
