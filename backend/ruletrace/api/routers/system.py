import json
from typing import Annotated

from fastapi import APIRouter, Depends

from ruletrace import __version__
from ruletrace.api.deps import get_service
from ruletrace.api.schemas import SystemInfoOut
from ruletrace.config import LLMProvider
from ruletrace.errors import NotFoundError
from ruletrace.services import RuleTraceService

router = APIRouter(prefix="/api", tags=["system"])
Service = Annotated[RuleTraceService, Depends(get_service)]


@router.get("/health")
def health(service: Service) -> dict:
    return {"status": "ok", "chunks_indexed": len(service.index) if service.index else 0}


@router.get("/system", response_model=SystemInfoOut)
def system_info(service: Service) -> SystemInfoOut:
    s = service.settings
    if s.llm_provider == LLMProvider.EXTRACTIVE:
        notice = "No LLM is used. Answers are built from verified quotations. Documents never leave this server."
    elif s.sends_data_externally:
        notice = (
            f"Retrieved document passages are sent to an external LLM service ({s.llm_provider.value}). "
            "Do not upload documents you are not allowed to share with that provider."
        )
    else:
        notice = "A local LLM (Ollama) is used. Documents stay on this machine."
    return SystemInfoOut(
        version=__version__,
        embedding_backend=s.embedding_backend.value,
        embedding_model=service.embedder.name,
        reranker=service.reranker.name if service.reranker else "none",
        llm_provider=s.llm_provider.value,
        llm_model=s.llm_model if s.llm_provider != LLMProvider.EXTRACTIVE else None,
        sends_data_externally=s.sends_data_externally,
        privacy_notice=notice,
        read_only=s.read_only,
        max_upload_mb=s.max_upload_mb,
        supported_formats=["pdf", "docx", "txt", "md"],
    )


@router.get("/stats")
def stats(service: Service) -> dict:
    """Overview numbers computed from the current library (no sample data)."""
    return service.stats()


@router.get("/evaluation")
def evaluation_results(service: Service) -> dict:
    """The latest saved benchmark report (produced by scripts/run_evaluation.py)."""
    path = service.settings.eval_dir / "results" / "latest.json"
    if not path.exists():
        raise NotFoundError(
            "No evaluation report yet. Run: uv run python ../scripts/run_evaluation.py"
        )
    return json.loads(path.read_text(encoding="utf-8"))
