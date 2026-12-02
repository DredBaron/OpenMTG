from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload
from database import get_db
from features import is_enabled, require_feature
from models.location import CUSTOM_KIND, LOCATION_KINDS
from security import get_current_user
import models
import schemas
import services.locations as locations_service
import services.photo_files as photo_files


status_router = APIRouter(prefix="/locations", tags=["locations"])
router = APIRouter(
    prefix="/locations",
    tags=["locations"],
    dependencies=[Depends(require_feature(locations_service.FEATURE))],
)


@status_router.get("/status")
def locations_status(db: Session = Depends(get_db)):
    return {"enabled": is_enabled(db, locations_service.FEATURE)}


@router.get("/types", response_model=list[schemas.CustomLocationTypeOut])
def list_custom_types(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    usage = dict(
        db.query(models.Location.custom_type_id, func.count(models.Location.id))
        .filter(models.Location.user_id == current_user.id, models.Location.custom_type_id.isnot(None))
        .group_by(models.Location.custom_type_id)
        .all()
    )
    types = (
        db.query(models.CustomLocationType)
        .filter(models.CustomLocationType.user_id == current_user.id)
        .order_by(func.lower(models.CustomLocationType.name))
        .all()
    )
    return [
        schemas.CustomLocationTypeOut(id=t.id, name=t.name, location_count=usage.get(t.id, 0))
        for t in types
    ]


@router.post("/types", response_model=schemas.CustomLocationTypeOut, status_code=201)
def create_custom_type(
    payload: schemas.CreateCustomLocationTypeRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    wanted = payload.name.lower()
    if wanted in {label.lower() for label in LOCATION_KINDS.values()}:
        raise HTTPException(status_code=409, detail=f"{payload.name} is already a built-in location type")
    taken = (
        db.query(models.CustomLocationType)
        .filter(
            models.CustomLocationType.user_id == current_user.id,
            func.lower(models.CustomLocationType.name) == wanted,
        )
        .first()
    )
    if taken:
        raise HTTPException(status_code=409, detail=f"Location type named {taken.name} already exists")

    custom_type = models.CustomLocationType(user_id=current_user.id, name=payload.name)
    db.add(custom_type)
    db.commit()
    db.refresh(custom_type)
    return schemas.CustomLocationTypeOut(id=custom_type.id, name=custom_type.name)


@router.delete("/types/{type_id}", status_code=204)
def delete_custom_type(
    type_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    custom_type = locations_service.get_owned_custom_type(db, current_user.id, type_id)
    in_use = (
        db.query(func.count(models.Location.id))
        .filter(models.Location.custom_type_id == custom_type.id)
        .scalar()
    )
    if in_use:
        noun = "location uses" if in_use == 1 else "locations use"
        raise HTTPException(
            status_code=409,
            detail=f"{in_use} {noun} this type. Change their type before deleting it.",
        )
    db.delete(custom_type)
    db.commit()


# Locations

def _location_out(db: Session, location: models.Location) -> schemas.LocationOut:
    card_count = (
        db.query(func.coalesce(func.sum(models.CollectionEntry.quantity), 0))
        .filter(models.CollectionEntry.location_id == location.id)
        .scalar()
    )
    deck_count = (
        db.query(func.count(models.Deck.id))
        .filter(models.Deck.location_id == location.id)
        .scalar()
    )
    return _to_out(location, card_count, deck_count)


def _to_out(location: models.Location, card_count: int, deck_count: int) -> schemas.LocationOut:
    return schemas.LocationOut(
        id=location.id,
        name=location.name,
        kind=location.kind,
        custom_type_id=location.custom_type_id,
        type_label=location.type_label,
        notes=location.notes,
        card_count=card_count or 0,
        deck_count=deck_count or 0,
        created_at=location.created_at,
    )


def _ensure_name_free(db: Session, user_id: int, name: str, exclude_id: int | None = None) -> None:
    query = db.query(models.Location).filter(
        models.Location.user_id == user_id,
        func.lower(models.Location.name) == name.lower(),
    )
    if exclude_id is not None:
        query = query.filter(models.Location.id != exclude_id)
    if query.first():
        raise HTTPException(status_code=409, detail=f"You already have a location named {name}")


def _notes(value: str | None) -> str | None:
    return (value or "").strip() or None


@router.get("", response_model=list[schemas.LocationOut])
def list_locations(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    locations = (
        db.query(models.Location)
        .options(joinedload(models.Location.custom_type))
        .filter(models.Location.user_id == current_user.id)
        .order_by(func.lower(models.Location.name))
        .all()
    )
    card_counts = dict(
        db.query(models.CollectionEntry.location_id, func.sum(models.CollectionEntry.quantity))
        .filter(
            models.CollectionEntry.user_id == current_user.id,
            models.CollectionEntry.location_id.isnot(None),
        )
        .group_by(models.CollectionEntry.location_id)
        .all()
    )
    deck_counts = dict(
        db.query(models.Deck.location_id, func.count(models.Deck.id))
        .filter(models.Deck.user_id == current_user.id, models.Deck.location_id.isnot(None))
        .group_by(models.Deck.location_id)
        .all()
    )
    return [
        _to_out(location, card_counts.get(location.id, 0), deck_counts.get(location.id, 0))
        for location in locations
    ]


@router.post("", response_model=schemas.LocationOut, status_code=201)
def create_location(
    payload: schemas.CreateLocationRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _ensure_name_free(db, current_user.id, payload.name)
    custom_type_id = None
    if payload.kind == CUSTOM_KIND:
        custom_type_id = locations_service.get_owned_custom_type(db, current_user.id, payload.custom_type_id).id

    location = models.Location(
        user_id=current_user.id,
        name=payload.name,
        kind=payload.kind,
        custom_type_id=custom_type_id,
        notes=_notes(payload.notes),
    )
    db.add(location)
    db.commit()
    db.refresh(location)
    return _to_out(location, 0, 0)


@router.patch("/{location_id}", response_model=schemas.LocationOut)
def update_location(
    location_id: int,
    payload: schemas.UpdateLocationRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    location = locations_service.get_owned_location(db, current_user.id, location_id)

    if payload.name is not None:
        _ensure_name_free(db, current_user.id, payload.name, exclude_id=location.id)
        location.name = payload.name
    if payload.kind is not None:
        if payload.kind == CUSTOM_KIND:
            location.custom_type_id = locations_service.get_owned_custom_type(
                db, current_user.id, payload.custom_type_id
            ).id
        else:
            location.custom_type_id = None
        location.kind = payload.kind
    if payload.notes is not None:
        location.notes = _notes(payload.notes)

    db.commit()
    db.refresh(location)
    return _location_out(db, location)


@router.delete("/{location_id}", status_code=204)
def delete_location(
    location_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    location = locations_service.get_owned_location(db, current_user.id, location_id)
    removed_paths = locations_service.delete_location(db, location)
    db.commit()
    photo_files.remove_files(removed_paths)
