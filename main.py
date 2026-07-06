import logging
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from models import LogOperation
from explainer import explain_operations

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("log_explainer")

app = FastAPI(title="Log Explainer", version="1.0.0")


class ExplainResponse(BaseModel):
    summary: str
    operations: list[str]


@app.get("/")
async def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "log-explainer"}


@app.post("/explain", response_model=ExplainResponse)
async def explain(ops: list[LogOperation]) -> ExplainResponse:
    if not ops:
        raise HTTPException(status_code=400, detail="Empty operations list")

    logger.info("Received %d operation(s) to explain", len(ops))

    try:
        summary, lines = explain_operations(ops)
    except Exception as exc:
        logger.exception("Failed to explain operations: %s", exc)
        raise HTTPException(status_code=500, detail="Failed to process log operations") from exc

    logger.info("Explained %d operation(s) successfully", len(lines))
    return ExplainResponse(summary=summary, operations=lines)
