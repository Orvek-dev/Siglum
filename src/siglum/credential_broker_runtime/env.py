from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Final

_SECRET_ENV_PREFIX: Final = "SIGLUM_SECRET_"


def scrub_secret_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if env is None else env
    return {key: value for key, value in source.items() if not key.startswith(_SECRET_ENV_PREFIX)}
