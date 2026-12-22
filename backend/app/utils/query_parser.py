
from enum import Enum
from typing import TypeVar
from uuid import UUID

from app.core.exceptions import AppValidationError

E = TypeVar("E", bound=Enum)


def parse_str_list(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    return [item.strip() for item in raw.split(",")]


def invalid(field: str, issue: str) -> AppValidationError:
    return AppValidationError(details=[{"field": field, "issue": issue}])


def parse_uuid_list(raw: str | None, field_name: str = "environment_id") -> list[UUID] | None:
    if raw is None:
        return None
    try:
        return [UUID(value.strip()) for value in raw.split(",")]
    except ValueError as exc:
        raise invalid(field_name, "Giá trị phải là UUID hợp lệ.") from exc


def parse_enum_list(raw: str | None, enum_cls: type[E], field_name: str) -> list[E] | None:
    items = parse_str_list(raw)
    if items is None:
        return None
    try:
        return [enum_cls(item) for item in items]
    except ValueError as exc:
        allowed = ", ".join(member.value for member in enum_cls)
        raise invalid(field_name, f"Giá trị cho phép: {allowed}.") from exc


def validate_include_param(raw: str | None, allowed: set[str]) -> set[str]:
    items = set(parse_str_list(raw) or [])
    if items - allowed:
        raise invalid("include", f"Giá trị cho phép: {', '.join(sorted(allowed))}.")
    return items


def validate_sort_param(raw_sort: str, whitelist: set[str]) -> list[tuple[str, str]]:
    specs = []
    for token in raw_sort.split(","):
        token = token.strip()
        field = token.removeprefix("-")
        if field not in whitelist:
            raise invalid("sort", f"Trường sắp xếp cho phép: {', '.join(sorted(whitelist))}.")
        specs.append((field, "desc" if token.startswith("-") else "asc"))
    return specs
