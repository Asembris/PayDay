"""Explicit billable investigation requests and newline-delimited progress events."""

from collections.abc import Iterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from payday.agent.contracts import Investigation, InvestigationResult
from payday.agent.runtime import run_events

router = APIRouter(prefix="/api/investigations", tags=["investigation"])


@router.post("")
def investigate_payment(request: Investigation) -> InvestigationResult:
    for item in run_events(request):
        if isinstance(item, InvestigationResult):
            return item
    raise RuntimeError("Investigation worker returned no result")


@router.post(
    "/stream",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "One Event per line followed by the terminal InvestigationResult.",
            "content": {
                "application/x-ndjson": {
                    "schema": {"type": "string"},
                    "x-line-schemas": [
                        {"$ref": "#/components/schemas/Event"},
                        {"$ref": "#/components/schemas/InvestigationResult"},
                    ],
                }
            },
        }
    },
)
def stream_investigation(request: Investigation) -> StreamingResponse:
    def stream() -> Iterator[str]:
        for item in run_events(request):
            yield item.model_dump_json() + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")
