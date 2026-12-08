"""FastAPI dependency: the single RuleTraceService instance stored on app.state."""

from fastapi import Request

from ruletrace.services import RuleTraceService


def get_service(request: Request) -> RuleTraceService:
    return request.app.state.service
