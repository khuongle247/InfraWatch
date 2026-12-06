import time
from typing import Any
from uuid import UUID
import httpx
from fastapi import HTTPException, status
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.infrastructure import (Environment, Node)
from app.schemas.environment import (
    EnvironmentDetail,
    EnvironmentSummary,
    EnvironmentType,
    NodeCounts,
)

STALE_THRESHOLD_SECONDS = 120

async def _fetch_node_statuses_from_prometheus() -> tuple[dict[str, str] | None, list[dict[str, str]]]:
    """
        Truy vấn Prometheus API (/api/v1/query?query=up{job="node"}) để lấy trạng thái mới nhất của các node.
        Áp dụng Degraded Mode (Mục 2.3) và Quy tắc suy diễn trạng thái (Mục 9.2).
    """
    warnings: list[dict[str, str]] = []
    prometheus_url = f"{settings.PROMETHEUS_URL}/api/v1/query"

    try:
        # Timeout mặc định 5s theo Mục 2.3
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(prometheus_url, params={"query": 'up{job="node"}'})
            response.raise_for_status()
            payload = response.json()

        if payload.get("status") != "success":
            raise ValueError("Prometheus trả về trạng thái không thành công.")

        results = payload.get("data", {}).get("result", [])
        now_ts = time.time()
        node_status_map: dict[str, str] = {}

        for item in results:
            metric_labels = item.get("metric", {})
            # Khớp khóa định danh node_id hoặc instance (Mục 1.3)
            node_key = metric_labels.get("node_id") or metric_labels.get("instance")
            if not node_key:
                continue

            value_pair = item.get("value", [])  # [timestamp, "1" | "0"]
            if len(value_pair) < 2:
                node_status_map[node_key] = "UNKNOWN"
                continue

            sample_ts = float(value_pair[0])
            up_val = str(value_pair[1])

            # Kiểm tra ngưỡng stale > 120 giây (Mục 9.2)
            if (now_ts - sample_ts) > STALE_THRESHOLD_SECONDS:
                node_status_map[node_key] = "UNKNOWN"
            elif up_val == "1":
                node_status_map[node_key] = "UP"
            elif up_val == "0":
                node_status_map[node_key] = "DOWN"
            else:
                node_status_map[node_key] = "UNKNOWN"

        return node_status_map, warnings

    except Exception:
        # Degraded Mode (Mục 2.3): Không sập API, gắn warning và đặt trạng thái UNKNOWN
        warnings.append(
            {
                "code": "PROMETHEUS_UNAVAILABLE",
                "message": "Không truy vấn được Prometheus; trạng thái node được đặt UNKNOWN.",
            }
        )
        return None, warnings


async def _calculate_node_counts_by_env(
    db: AsyncSession,
    env_ids: list[UUID],
    node_status_map: dict[str, str] | None,
) -> dict[UUID, NodeCounts]:
    """
    Đếm số lượng node theo trạng thái (total, up, down, unknown) cho danh sách environment_id.
    """
    counts_by_env: dict[UUID, NodeCounts] = {env_id: NodeCounts() for env_id in env_ids}
    if not env_ids:
        return counts_by_env

    # Lấy danh sách node thuộc các môi trường đang truy vấn từ PostgreSQL
    stmt = select(Node.environment_id, Node.node_id).where(Node.environment_id.in_(env_ids))
    result = await db.execute(stmt)
    nodes = result.all()

    for env_id, node_id in nodes:
        counts = counts_by_env[env_id]
        counts.total += 1

        # Nếu Prometheus lỗi (node_status_map is None) hoặc không có metric -> UNKNOWN
        if node_status_map is None:
            counts.unknown += 1
        else:
            status_str = node_status_map.get(node_id, "UNKNOWN")
            if status_str == "UP":
                counts.up += 1
            elif status_str == "DOWN":
                counts.down += 1
            else:
                counts.unknown += 1

    return counts_by_env

async def get_environments(
    db: AsyncSession,
    page: int,
    page_size: int,
    env_type: EnvironmentType | None,
    search_query: str | None,
    sort_fields: list[str],
) -> tuple[list[EnvironmentSummary], int, list[dict[str, str]]]:
    """
    API-001: GET /api/environments
    """
    #Filter condition  
    filters = []
    if env_type is not None:
        filters.append(Environment.type == env_type)

    if search_query:
        escaped_q = search_query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped_q}%"
        filters.append(
            or_(
                Environment.name.ilike(pattern),
                Environment.description.ilike(pattern),
            )
        )

    #Tổng số record thỏa điều kiện
    count_stmt = select(func.count(Environment.id)).where(*filters)
    total_items = (await db.execute(count_stmt)).scalar_one()

    #Xây dựng mệnh đề sắp xếp
    SORT_COLUMN_MAP = {
        "name": Environment.name,
        "created_at": Environment.created_at,
    }

    order_clauses = []
    for field in sort_fields:
        is_desc = field.startswith("-")
        col_name = field.lstrip("-")
        column = SORT_COLUMN_MAP.get(col_name)
        if column is not None:
            order_clauses.append(desc(column) if is_desc else asc(column))
        order_clauses.append(desc(column) if is_desc else asc(column))

    #Truy vấn phân trang
    offset = (page - 1) * page_size
    query_stmt = (
        select(Environment)
        .where(*filters)
        .order_by(*order_clauses)
        .offset(offset)
        .limit(page_size)
    )
    envs = (await db.execute(query_stmt)).scalars().all()

    #Lấy trạng thái node từ Prometheus & tính node_counts
    node_status_map, warnings = await _fetch_node_statuses_from_prometheus()
    env_ids = [env.id for env in envs]
    counts_by_env = await _calculate_node_counts_by_env(db, env_ids, node_status_map)

    #Map Schema EnvironmentSummary
    summaries = [
        EnvironmentSummary(
            id=env.id,
            name=env.name,
            type=env.type,
            description=env.description,
            node_counts=counts_by_env[env.id],
            created_at=env.created_at,
            updated_at=env.updated_at,
        )
        for env in envs
    ]

    return summaries, total_items, warnings


async def get_environment_by_id(
    db: AsyncSession,
    env_id: UUID,
) -> tuple[EnvironmentDetail | None, list[dict[str, str]]]:
    """
    API-002: GET /api/environments/{id}
    """
    stmt = select(Environment).where(Environment.id == env_id)
    env = (await db.execute(stmt)).scalar_one_or_none()

    if not env:
        return None, []

    node_status_map, warnings = await _fetch_node_statuses_from_prometheus()
    counts_by_env = await _calculate_node_counts_by_env(db, [env.id], node_status_map)

    detail = EnvironmentDetail(
        id=env.id,
        name=env.name,
        type=env.type,
        description=env.description,
        metadata=env.metadata_ or {},
        node_counts=counts_by_env[env.id],
        created_at=env.created_at,
        updated_at=env.updated_at,
    )
    return detail, warnings

async def update_environment(
    db: AsyncSession,
    env_id: UUID,
    update_data: dict[str, Any],
) -> tuple[EnvironmentDetail, list[dict[str, str]]]:
    """
    API-003: PATCH /api/environments/{id}
    """
    stmt = select(Environment).where(Environment.id == env_id)
    env = (await db.execute(stmt)).scalar_one_or_none()

    # Lỗi 404 NOT_FOUND nếu không tồn tại (Mục 3.1)
    if not env:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "NOT_FOUND",
                "message": f"Không tìm thấy môi trường với id '{env_id}'.",
            },
        )

    # Kiểm tra trùng tên môi trường -> 409 CONFLICT (Mục 2.3)
    if "name" in update_data and update_data["name"] is not None:
        new_name = update_data["name"]
        if new_name != env.name:
            dup_stmt = select(Environment.id).where(
                Environment.name == new_name,
                Environment.id != env_id,
            )
            existing = (await db.execute(dup_stmt)).scalar_one_or_none()
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "CONFLICT",
                        "message": f"Tên môi trường '{new_name}' đã tồn tại trong hệ thống.",
                    },
                )
        env.name = new_name

    if "description" in update_data:
        env.description = update_data["description"]

    if "metadata" in update_data and update_data["metadata"] is not None:
        # Gộp hoặc ghi đè metadata JSONB
        env.metadata_ = update_data["metadata"]

    await db.commit()
    await db.refresh(env)

    # Trả về chi tiết sau khi cập nhật (kèm node_counts)
    detail, warnings = await get_environment_by_id(db=db, env_id=env.id)
    return detail, warnings