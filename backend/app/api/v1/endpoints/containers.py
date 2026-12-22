from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import get_container_service, get_current_user
from app.api.responses import paginated_response, single_response
from app.schemas.common import ErrorResponse, PaginatedResponse, SingleResponse
from app.schemas.container import ContainerDetail, ContainerItem, ContainerListQuery
from app.schemas.enums import ContainerStatus
from app.services.container_service import ContainerService
from app.utils.query_parser import parse_enum_list, parse_uuid_list, validate_include_param, validate_sort_param

router = APIRouter(
    prefix="/containers",
    tags=["Service - Containers"],
    dependencies=[Depends(get_current_user)],
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
Inventory = Annotated[ContainerService, Depends(get_container_service)]
CONTAINER_SORT = {"name", "status", "started_at"}


@router.get("", response_model=PaginatedResponse[ContainerItem], response_model_exclude_unset=True)
async def list_containers(request: Request, service: Inventory, query: Annotated[ContainerListQuery, Query()]):
    result = await service.list_containers(
        page=query.page,
        page_size=query.page_size,
        node_ids=parse_uuid_list(query.node_id, "node_id"),
        environment_ids=parse_uuid_list(query.environment_id, "environment_id"),
        statuses=parse_enum_list(query.status, ContainerStatus, "status"),
        search_query=query.q,
        sort_specs=validate_sort_param(query.sort, CONTAINER_SORT),
        include_latest_metrics="latest_metrics" in validate_include_param(query.include, {"latest_metrics"}),
    )
    return paginated_response(request, result)


@router.get(
    "/{id}",
    response_model=SingleResponse[ContainerDetail],
    response_model_exclude_unset=True,
    responses={404: {"model": ErrorResponse}},
)
async def get_container_detail(request: Request, id: UUID, service: Inventory):
    return single_response(request, await service.get_container_by_id(container_id=id))
