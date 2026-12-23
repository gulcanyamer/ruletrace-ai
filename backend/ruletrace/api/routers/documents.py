from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse

from ruletrace.api.deps import get_service
from ruletrace.api.schemas import ChunkOut, DocumentDetailOut, DocumentOut, UploadResultOut
from ruletrace.errors import ReadOnlyError, ValidationFailed
from ruletrace.services import RuleTraceService, UploadOutcome

router = APIRouter(prefix="/api/documents", tags=["documents"])
Service = Annotated[RuleTraceService, Depends(get_service)]


def require_writable(service: Service) -> None:
    if service.settings.read_only:
        raise ReadOnlyError("This demo is read-only: uploads, deletes and resets are disabled.")


Writable = Depends(require_writable)

_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
}


def _outcomes(service: RuleTraceService, outcomes: list[UploadOutcome]) -> list[UploadResultOut]:
    _, latest = service.list_documents()
    return [
        UploadResultOut(
            filename=o.filename,
            status="ingested" if o.document else "rejected",
            document=DocumentOut.of(service.get_document(o.document.id), latest)
            if o.document
            else None,
            warnings=o.warnings,
            error=o.error,
        )
        for o in outcomes
    ]


@router.get("", response_model=list[DocumentOut])
def list_documents(service: Service) -> list[DocumentOut]:
    docs, latest = service.list_documents()
    return [DocumentOut.of(d, latest) for d in docs]


@router.post("", response_model=list[UploadResultOut], status_code=201, dependencies=[Writable])
async def upload_documents(
    service: Service, files: Annotated[list[UploadFile], File()]
) -> list[UploadResultOut]:
    limit = service.settings.max_upload_mb * 1024 * 1024
    payload = []
    for f in files:
        data = await f.read(limit + 1)  # never read more than the limit into memory
        if len(data) > limit:
            raise ValidationFailed(
                f"'{f.filename}' exceeds the {service.settings.max_upload_mb} MB limit."
            )
        payload.append((f.filename or "upload", data))
    return _outcomes(service, service.upload(payload))


@router.post("/demo/reset", response_model=list[UploadResultOut], dependencies=[Writable])
def reset_demo(service: Service) -> list[UploadResultOut]:
    """Delete every document and reload the synthetic demo corpus."""
    return _outcomes(service, service.load_demo_documents(reset=True))


@router.get("/{doc_id}", response_model=DocumentDetailOut)
def get_document(doc_id: str, service: Service) -> DocumentDetailOut:
    doc = service.get_document(doc_id)
    _, latest = service.list_documents()
    base = DocumentOut.of(doc, latest).model_dump()
    return DocumentDetailOut(
        **base, chunks=[ChunkOut.of(r) for r in service.document_records(doc_id)]
    )


@router.get("/{doc_id}/file")
def download_file(doc_id: str, service: Service) -> FileResponse:
    path, doc = service.document_file(doc_id)
    return FileResponse(
        path,
        media_type=_MEDIA_TYPES.get(doc.file_format),
        filename=doc.filename,
        content_disposition_type="inline",
    )


@router.delete("/{doc_id}", status_code=204, dependencies=[Writable])
def delete_document(doc_id: str, service: Service) -> None:
    service.delete_document(doc_id)
