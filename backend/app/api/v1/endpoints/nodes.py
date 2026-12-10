
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import get_current_user, get_node_service, get_request_id
from app.schemas.common import PaginatedResponse, PaginationMeta, ResponseMeta, SingleResponse
from app.schemas.container import ContainerItem
from app.schemas.enums import ContainerStatus, EnvironmentType, NodeStatus, ServiceStatus
from app.schemas.node import NodeDetail, NodeFilterOptions, NodeGroupedResponse, NodeItem, NodeListQuery
from app.schemas.service import ServiceItem
from app.services.node_service import NodeService
from app.utils.query_parser import parse_enum_list, parse_str_list, parse_uuid_list, validate_include_param, validate_sort_param

router = APIRouter(prefix="/nodes", tags=["Host - Nodes"], dependencies=[Depends(get_current_user)])
Inventory = Annotated[NodeService, Depends(get_node_service)]
NODE_SORT = {"node_id", "hostname", "status", "dc", "created_at"}
CONTAINER_SORT = {"name", "status", "created_at"}
SERVICE_SORT = {"name", "status"}


class EnvironmentScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: str | None = None


class GroupedQuery(EnvironmentScope):
    status: str | None = None
    group_by: Literal["dc_rack", "provider_region"] = "dc_rack"


class ChildListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    status: str | None = None
    q: str | None = None
    sort: str = "name"


def paginated_response(request, result):
    return PaginatedResponse(
        data=result.items,
        meta=PaginationMeta(
            request_id=get_request_id(request), pagination=result.pagination,
            warnings=result.warnings or None,
        ),
    )


def single_response(request, result):
    data, warnings = result
    return SingleResponse(
        data=data, meta=ResponseMeta(request_id=get_request_id(request), warnings=warnings or None)
    )


@router.get("", response_model=PaginatedResponse[NodeItem], response_model_exclude_unset=True)
async def list_nodes(request: Request, service: Inventory, query: Annotated[NodeListQuery, Query()]):
    result = await service.list_nodes(
        page=query.page, page_size=query.page_size,
        environment_id=parse_uuid_list(query.environment_id),
        env_types=parse_enum_list(query.env_type, EnvironmentType, "env_type"),
        statuses=parse_enum_list(query.status, NodeStatus, "status"),
        providers=parse_str_list(query.provider), regions=parse_str_list(query.region),
        dcs=parse_str_list(query.dc), racks=parse_str_list(query.rack),
        include_latest_metrics="latest_metrics" in validate_include_param(query.include, {"latest_metrics"}),
        search_query=query.q, sort_specs=validate_sort_param(query.sort, NODE_SORT),
    )
    return paginated_response(request, result)


@router.get("/filter-options", response_model=SingleResponse[NodeFilterOptions])
async def get_node_filter_options(request: Request, service: Inventory, query: Annotated[EnvironmentScope, Query()]):
    return single_response(request, await service.get_filter_options(
        environment_id=parse_uuid_list(query.environment_id)
    ))


@router.get("/grouped", response_model=SingleResponse[NodeGroupedResponse])
async def get_grouped_nodes(request: Request, service: Inventory, query: Annotated[GroupedQuery, Query()]):
    return single_response(request, await service.get_grouped_nodes(
        environment_id=parse_uuid_list(query.environment_id),
        statuses=parse_enum_list(query.status, NodeStatus, "status"), group_by=query.group_by,
    ))


@router.get("/{id}", response_model=SingleResponse[NodeDetail], response_model_exclude_unset=True)
async def get_node_detail(request: Request, id: UUID, service: Inventory):
    return single_response(request, await service.get_node_by_id(node_id=id))


@router.get("/{id}/containers", response_model=PaginatedResponse[ContainerItem])
async def list_node_containers(request: Request, id: UUID, service: Inventory, query: Annotated[ChildListQuery, Query()]):
    result = await service.list_node_containers(
        node_id=id, page=query.page, page_size=query.page_size,
        statuses=parse_enum_list(query.status, ContainerStatus, "status"), search_query=query.q,
        sort_specs=validate_sort_param(query.sort, CONTAINER_SORT),
    )
    return paginated_response(request, result)


@router.get("/{id}/services", response_model=PaginatedResponse[ServiceItem])
async def list_node_services(request: Request, id: UUID, service: Inventory, query: Annotated[ChildListQuery, Query()]):
    result = await service.list_node_services(
        node_id=id, page=query.page, page_size=query.page_size,
        statuses=parse_enum_list(query.status, ServiceStatus, "status"), search_query=query.q,
        sort_specs=validate_sort_param(query.sort, SERVICE_SORT),
    )
    return paginated_response(request, result)
