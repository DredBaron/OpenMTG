from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class CollectionEntry(Base):
    __tablename__ = "collection_entries"

    id          = Column(Integer, primary_key=True, index=True)
    user_id     = Column(Integer, ForeignKey("users.id"), nullable=False)
    card_id     = Column(Integer, ForeignKey("cards.id"), nullable=False)
    quantity    = Column(Integer, default=1, nullable=False)
    foil        = Column(Boolean, default=False)
    condition   = Column(String(10), default="NM")
    language    = Column(String(10), default="en")
    notes       = Column(Text)
    is_favorite = Column(Boolean, default=False, server_default='false', nullable=False)
    in_showroom = Column(Boolean, default=False, server_default='false', nullable=False)
    on_loan     = Column(Boolean, default=False, server_default='false', nullable=False)
    loaned_to   = Column(Text, nullable=True)
    loan_date   = Column(DateTime(timezone=True), nullable=True)
    added_at    = Column(DateTime(timezone=True), server_default=func.now())
    location_id = Column(Integer, ForeignKey("locations.id"), nullable=True, index=True)
    showroom_show_location = Column(Boolean, default=False, server_default='false', nullable=False)


    __table_args__ = (
        UniqueConstraint("user_id", "card_id", "foil", "condition", "language", "location_id",
                         name="uq_collection_entry"),
        Index("uq_collection_entry_unassigned",
              "user_id", "card_id", "foil", "condition", "language",
              unique=True,
              sqlite_where=text("location_id IS NULL"),
              postgresql_where=text("location_id IS NULL")),
    )

    owner    = relationship("User", back_populates="collections")
    card     = relationship("Card", back_populates="collection_entries")
    photos   = relationship("CardPhoto", back_populates="entry", cascade="all, delete-orphan")
    location = relationship("Location")
