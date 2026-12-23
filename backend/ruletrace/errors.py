"""Domain exceptions mapped to HTTP responses by the API layer."""


class RuleTraceError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ReadOnlyError(RuleTraceError):
    status_code = 403
    code = "read_only"


class NotFoundError(RuleTraceError):
    status_code = 404
    code = "not_found"


class ValidationFailed(RuleTraceError):
    status_code = 422
    code = "validation_failed"


class UnsupportedFileError(RuleTraceError):
    status_code = 415
    code = "unsupported_file"


class DuplicateDocumentError(RuleTraceError):
    status_code = 409
    code = "duplicate_document"


class ProviderUnavailableError(RuleTraceError):
    status_code = 503
    code = "provider_unavailable"
