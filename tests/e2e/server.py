from __future__ import annotations

import os
from dataclasses import replace

import uvicorn

from accompaniment import api
from accompaniment.config import Settings


original_from_yaml = Settings.from_yaml


def numpy_settings(path):
    settings = original_from_yaml(path)
    return replace(
        settings,
        rendering=replace(settings.rendering, backend="numpy", sample_rate=8000),
    )


api.Settings.from_yaml = numpy_settings

if __name__ == "__main__":
    uvicorn.run(api.app, host="127.0.0.1", port=int(os.environ.get("E2E_PORT", "8173")))