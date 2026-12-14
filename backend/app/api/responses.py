from fastapi import Request

from app.api.dependencies import get_request_id
from app.schemas.common import PaginatedResponse, PaginationMeta, ResponseMeta, SingleResponse


def paginated_response(request: Request, result):
    return PaginatedResponse(
        data=result.items,
        meta=PaginationMeta(
            request_id=get_request_id(request), pagination=result.pagination,
            warnings=result.warnings or None,
        ),
    )


def single_response(request: Request, result):
    data, warnings = result
    return SingleResponse(
        data=data, meta=ResponseMeta(request_id=get_request_id(request), warnings=warnings or None)
    )
