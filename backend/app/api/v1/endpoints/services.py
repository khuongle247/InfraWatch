from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import get_current_user, get_service_inventory
from app.api.responses import paginated_response, single_response
from app.schemas.common import ErrorResponse, PaginatedResponse, SingleResponse
from app.schemas.enums import ServiceProtocol, ServiceStatus
from app.schemas.service import SERVICE_LIST_SORT_FIELDS, ServiceDetail, ServiceItem, ServiceListQuery
from app.services.service_service import ServiceInventory
from app.utils.query_parser import parse_enum_list, parse_uuid_list, validate_sort_param

router = APIRouter(
    prefix="/services",
    tags=["Service - Services"],
    dependencies=[Depends(get_current_user)],
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
Inventory = Annotated[ServiceInventory, Depends(get_service_inventory)]


@router.get("", response_model=PaginatedResponse[ServiceItem], summary="API-012 - List services")
async def list_services(request: Request, inventory: Inventory, query: Annotated[ServiceListQuery, Query()]):
    result = await inventory.list_services(
        page=query.page,
        page_size=query.page_size,
        environment_ids=parse_uuid_list(query.environment_id),
        statuses=parse_enum_list(query.status, ServiceStatus, "status"),
        protocols=parse_enum_list(query.protocol, ServiceProtocol, "protocol"),
        search_query=query.q,
        sort_specs=validate_sort_param(query.sort, SERVICE_LIST_SORT_FIELDS),
    )
    return paginated_response(request, result)


@router.get(
    "/{id}",
    response_model=SingleResponse[ServiceDetail],
    summary="API-013 - Service details",
    responses={404: {"model": ErrorResponse}},
)
async def get_service_detail(request: Request, id: UUID, inventory: Inventory):
    return single_response(request, await inventory.get_service_by_id(service_id=id))
