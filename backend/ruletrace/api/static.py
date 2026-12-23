"""Serves the statically exported Next.js frontend from the API process."""

from __future__ import annotations

from pathlib import PurePosixPath

from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope


class ExportedFrontend(StaticFiles):
    """`next build` with `output: "export"` writes /assistant as assistant.html."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        if path.startswith("api/"):  # unknown API routes stay JSON 404s, not HTML pages
            raise HTTPException(status_code=404)
        if path != "." and not PurePosixPath(path).suffix:
            path = f"{path}.html"
        return await super().get_response(path, scope)
