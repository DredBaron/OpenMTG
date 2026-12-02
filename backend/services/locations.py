from fastapi import HTTPException
from sqlalchemy.orm import Session

from features import ensure_enabled
import models
import services.photo_files as photo_files

FEATURE = "locations_enabled"


def require_enabled(db: Session) -> None:
    ensure_enabled(db, FEATURE)


def get_owned_location(db: Session, user_id: int, location_id: int) -> models.Location:
    location = (
        db.query(models.Location)
        .filter(models.Location.id == location_id, models.Location.user_id == user_id)
        .first()
    )
    if not location:
        raise HTTPException(status_code=404, detail="Location not found")
    return location


def get_owned_custom_type(db: Session, user_id: int, type_id: int) -> models.CustomLocationType:
    custom_type = (
        db.query(models.CustomLocationType)
        .filter(models.CustomLocationType.id == type_id, models.CustomLocationType.user_id == user_id)
        .first()
    )
    if not custom_type:
        raise HTTPException(status_code=404, detail="Location type not found")
    return custom_type


def resolve_location_id(db: Session, user_id: int, location_id: int | None) -> int | None:
    require_enabled(db)
    if location_id is None:
        return None
    return get_owned_location(db, user_id, location_id).id


def find_matching_entry(
    db: Session,
    *,
    user_id: int,
    card_id: int,
    foil: bool,
    condition: str,
    language: str,
    location_id: int | None,
    exclude_id: int | None = None,
) -> models.CollectionEntry | None:
    entry = models.CollectionEntry
    query = db.query(entry).filter(
        entry.user_id == user_id,
        entry.card_id == card_id,
        entry.foil == foil,
        entry.condition == condition,
        entry.language == language,
        entry.location_id.is_(None) if location_id is None else entry.location_id == location_id,
    )
    if exclude_id is not None:
        query = query.filter(entry.id != exclude_id)
    return query.first()


def find_duplicate_of(db: Session, entry: models.CollectionEntry) -> models.CollectionEntry | None:
    return find_matching_entry(
        db,
        user_id=entry.user_id,
        card_id=entry.card_id,
        foil=entry.foil,
        condition=entry.condition,
        language=entry.language,
        location_id=entry.location_id,
        exclude_id=entry.id,
    )


def merge_entry_into(db: Session, src: models.CollectionEntry, dst: models.CollectionEntry) -> list[str]:
    dst.quantity += src.quantity
    dst_sides = {photo.side for photo in dst.photos}
    removed_paths = []
    for photo in list(src.photos):
        if photo.side in dst_sides:
            removed_paths.append(photo.file_path)
        else:
            new_path = photo_files.copy_for_entry(photo.file_path, dst.id, photo.side)
            if new_path != photo.file_path:
                removed_paths.append(photo.file_path)
                photo.file_path = new_path
            photo.entry = dst
    db.delete(src)
    return removed_paths


def delete_location(db: Session, location: models.Location) -> list[str]:
    removed_paths = []
    entries = (
        db.query(models.CollectionEntry)
        .filter(models.CollectionEntry.location_id == location.id)
        .all()
    )
    for entry in entries:
        duplicate = find_matching_entry(
            db,
            user_id=entry.user_id,
            card_id=entry.card_id,
            foil=entry.foil,
            condition=entry.condition,
            language=entry.language,
            location_id=None,
        )
        if duplicate:
            removed_paths.extend(merge_entry_into(db, entry, duplicate))
        else:
            entry.location_id = None
            entry.showroom_show_location = False

    db.query(models.Deck).filter(models.Deck.location_id == location.id).update(
        {models.Deck.location_id: None, models.Deck.showroom_show_location: False},
        synchronize_session="fetch",
    )
    db.flush()
    db.delete(location)
    return removed_paths
