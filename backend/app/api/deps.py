"""Shared FastAPI dependencies."""

from typing import Annotated

from fastapi import Depends, Query


def pagination(
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> tuple[int, int]:
    """Reusable ``limit``/``offset`` pagination query parameters."""
    return limit, offset


LimitOffset = Annotated[tuple[int, int], Depends(pagination)]
