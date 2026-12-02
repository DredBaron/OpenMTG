from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


LOCATION_KINDS = {
    "binder":       "Binder",
    "box":          "Box",
    "display_case": "Display Case",
    "bag":          "Bag",
    "deck":         "Deck",
}
CUSTOM_KIND = "custom"


class CustomLocationType(Base):
    __tablename__ = "custom_location_types"

    id         = Column(Integer, primary_key=True, index=True)
    user_id    = Column(Integer, ForeignKey("users.id"), nullable=False)
    name       = Column(String(50), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_custom_location_type"),
    )

    owner     = relationship("User", back_populates="custom_location_types")
    locations = relationship("Location", back_populates="custom_type")


class Location(Base):
    __tablename__ = "locations"

    id             = Column(Integer, primary_key=True, index=True)
    user_id        = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name           = Column(String(100), nullable=False)
    kind           = Column(String(20), nullable=False)
    custom_type_id = Column(Integer, ForeignKey("custom_location_types.id"), nullable=True)
    notes          = Column(Text, nullable=True)
    created_at     = Column(DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc))

    owner       = relationship("User", back_populates="locations")
    custom_type = relationship("CustomLocationType", back_populates="locations")

    @property
    def type_label(self) -> str:
        if self.kind == CUSTOM_KIND and self.custom_type is not None:
            return self.custom_type.name
        return LOCATION_KINDS.get(self.kind, "Custom")
