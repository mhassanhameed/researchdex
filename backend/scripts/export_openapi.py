"""Write the OpenAPI schema without starting a server, ready for TypeScript generation.

WebSocket messages and event payloads do not appear in OpenAPI on their own, so their
contracts are merged into its components.

Usage (from backend/): uv run python -m scripts.export_openapi ../frontend/openapi.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel

from app.contracts import (
    ImplementationPayload,
    PlanCreatedPayload,
    RevisionCreatedPayload,
    RunFinishedPayload,
    RunMetricsPayload,
    RunStartedPayload,
    StreamMessage,
    StudyClassifiedPayload,
    StudyTransitionPayload,
)
from app.core.config import Environment, Settings
from app.main import create_app

_EXTRA: Final[tuple[type[BaseModel], ...]] = (
    StreamMessage,
    StudyTransitionPayload,
    RevisionCreatedPayload,
    StudyClassifiedPayload,
    PlanCreatedPayload,
    ImplementationPayload,
    RunStartedPayload,
    RunMetricsPayload,
    RunFinishedPayload,
)
_REF: Final = "#/components/schemas/{model}"


def build_schema() -> dict[str, Any]:
    # Production's settings hide the docs but do not change the routes that matter here.
    schema = create_app(Settings(app_env=Environment.LOCAL, _env_file=None)).openapi()
    components: dict[str, Any] = schema["components"]["schemas"]
    for model in _EXTRA:
        extra = model.model_json_schema(ref_template=_REF, mode="serialization")
        components.update(extra.pop("$defs", {}))
        components[model.__name__] = extra
    return schema


def main() -> None:
    Path(sys.argv[1]).write_text(json.dumps(build_schema(), indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
