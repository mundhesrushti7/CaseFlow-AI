"""Customer model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.claim import Claim
    from app.models.policy import Policy


class Customer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A policyholder who owns policies and files claims."""

    __tablename__ = "customers"

    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(String(500))

    policies: Mapped[list[Policy]] = relationship(back_populates="customer")
    claims: Mapped[list[Claim]] = relationship(back_populates="customer")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<Customer id={self.id} email={self.email!r}>"
