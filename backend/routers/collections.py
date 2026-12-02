import logging
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, UploadFile, File, status
from fastapi.responses import FileResponse
from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload
from database import get_db
from import_limits import IMPORT_RATE_LIMIT, import_lines
from limiter import limiter, user_or_ip_key
from security import get_current_user
import os
import re
from schemas import AddCardRequest, UpdateCardRequest, ImportResult, ImportRequest
from constants import CONDITION_MULTIPLIERS, MAX_PHOTO_BYTES
from markets import MARKETS, resolve_base_currency_and_rate

import models
import schemas
import services.locations as locations_service
import services.photo_files as photo_files
import services.scryfall as scryfall_service
from services.scryfall_queue import scryfall_queue, Priority

VALID_SIDES = {"front", "back"}


router = APIRouter(prefix="/collection", tags=["collection"])


@router.get("", response_model=list[schemas.CollectionEntryOut])
def get_collection(
    search: str | None = Query(None, description="Filter by card name"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    query = (
        db.query(models.CollectionEntry)
        .options(joinedload(models.CollectionEntry.card),
                 joinedload(models.CollectionEntry.photos))
        .filter(models.CollectionEntry.user_id == current_user.id)
    )
    if search:
        query = query.join(models.Card).filter(
            models.Card.name.ilike(f"%{search}%")
        )
    entries = query.order_by(models.CollectionEntry.added_at.desc()).limit(10000).all()

    in_decks = dict(
        db.query(models.DeckCard.card_id, func.sum(models.DeckCard.quantity))
        .join(models.Deck, models.Deck.id == models.DeckCard.deck_id)
        .filter(models.Deck.user_id == current_user.id)
        .group_by(models.DeckCard.card_id)
        .all()
    )
    for entry in entries:
        entry.in_decks = in_decks.get(entry.card_id, 0)

    return entries


@router.post("", response_model=schemas.CollectionEntryOut, status_code=201)
def add_card(
    payload: AddCardRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    location_id = None
    if payload.location_id is not None:
        location_id = locations_service.resolve_location_id(db, current_user.id, payload.location_id)

    card = scryfall_service.get_card_by_scryfall_id(payload.scryfall_id, db)
    if not card:
        raise HTTPException(status_code=404, detail="Card not found on Scryfall")

    existing = locations_service.find_matching_entry(
        db,
        user_id=current_user.id,
        card_id=card.id,
        foil=payload.foil,
        condition=payload.condition,
        language=payload.language,
        location_id=location_id,
    )

    if existing:
        existing.quantity += payload.quantity
        db.commit()
        db.refresh(existing)
        response.status_code = status.HTTP_200_OK
        return existing

    entry = models.CollectionEntry(
        user_id=current_user.id,
        card_id=card.id,
        quantity=payload.quantity,
        foil=payload.foil,
        condition=payload.condition,
        language=payload.language,
        notes=payload.notes,
        location_id=location_id,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.patch("/{entry_id}", response_model=schemas.CollectionEntryOut)
def update_entry(
    entry_id: int,
    payload: UpdateCardRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    entry = (
        db.query(models.CollectionEntry)
        .options(joinedload(models.CollectionEntry.card),
                 joinedload(models.CollectionEntry.photos))
        .filter(
            models.CollectionEntry.id == entry_id,
            models.CollectionEntry.user_id == current_user.id,
        )
        .first()
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Collection entry not found")

    if payload.scryfall_id and payload.scryfall_id != entry.card.scryfall_id:
        card = scryfall_service.get_card_by_scryfall_id(payload.scryfall_id, db)
        if not card:
            raise HTTPException(status_code=404, detail="Replacement card not found on Scryfall")
        entry.card_id = card.id

    if payload.quantity is not None:
        entry.quantity = payload.quantity
    if payload.foil is not None:
        entry.foil = payload.foil
    if payload.condition is not None:
        entry.condition = payload.condition
    if payload.language is not None:
        entry.language = payload.language
    if payload.notes is not None:
        entry.notes = payload.notes
    if payload.is_favorite is not None:
        entry.is_favorite = payload.is_favorite
    if payload.in_showroom is not None:
        entry.in_showroom = payload.in_showroom
    if payload.on_loan is not None:
        entry.on_loan = payload.on_loan
        if not payload.on_loan:
            entry.loaned_to = None
            entry.loan_date = None
    if payload.loaned_to is not None:
        entry.loaned_to = payload.loaned_to
    if payload.loan_date is not None:
        entry.loan_date = payload.loan_date
    if "location_id" in payload.model_fields_set:
        entry.location_id = locations_service.resolve_location_id(db, current_user.id, payload.location_id)
    if payload.showroom_show_location is not None:
        locations_service.require_enabled(db)
        entry.showroom_show_location = payload.showroom_show_location

    duplicate = locations_service.find_duplicate_of(db, entry)
    if duplicate:
        removed_paths = locations_service.merge_entry_into(db, entry, duplicate)
        db.commit()
        photo_files.remove_files(removed_paths)
        db.refresh(duplicate)
        return duplicate

    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/{entry_id}", status_code=204)
def remove_card(
    entry_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    entry = (
        db.query(models.CollectionEntry)
        .filter(
            models.CollectionEntry.id == entry_id,
            models.CollectionEntry.user_id == current_user.id,
        )
        .first()
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Collection entry not found")

    photo_paths = photo_files.entry_photo_paths(entry)
    db.delete(entry)
    db.commit()
    photo_files.remove_files(photo_paths)

@router.get("/stats")
def get_stats(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    return compute_collection_stats(db, current_user)


def compute_collection_stats(db: Session, user: models.User) -> dict:
    uid = user.id
    currency = user.preferred_currency

    base_currency, rate, currency = resolve_base_currency_and_rate(db, currency)

    normal_col_name = f"price_{base_currency}"
    foil_col_name = f"price_{base_currency}_foil"
    normal_col = getattr(models.Card, normal_col_name)
    foil_col = getattr(models.Card, foil_col_name)

    price_expr = case(
        (
            (models.CollectionEntry.foil == True) & (foil_col != None),
            foil_col,
        ),
        else_=normal_col,
    )

    multiplier_expr = case(
    *[(models.CollectionEntry.condition == k, v) for k, v in CONDITION_MULTIPLIERS.items()],
    else_=1.0,
)
    value_expr = (
        func.coalesce(price_expr, 0.0)
        * models.CollectionEntry.quantity
        * multiplier_expr
        * rate
    )

    total_cards, unique_cards = db.query(
        func.sum(models.CollectionEntry.quantity),
        func.count(models.CollectionEntry.id),
    ).filter(models.CollectionEntry.user_id == uid).one()

    if not unique_cards:
        return {}

    sets_represented = (
        db.query(func.count(func.distinct(models.Card.set_code)))
        .select_from(models.CollectionEntry)
        .join(models.CollectionEntry.card)
        .filter(models.CollectionEntry.user_id == uid)
        .scalar()
    )

    total_value = (
        db.query(func.sum(value_expr))
        .select_from(models.CollectionEntry)
        .join(models.CollectionEntry.card)
        .filter(models.CollectionEntry.user_id == uid)
        .scalar() or 0.0
    )

    rarity_rows = (
        db.query(
            models.Card.rarity,
            func.sum(models.CollectionEntry.quantity).label("count"),
            func.sum(value_expr).label("value"),
        )
        .select_from(models.CollectionEntry)
        .join(models.CollectionEntry.card)
        .filter(models.CollectionEntry.user_id == uid)
        .group_by(models.Card.rarity)
        .all()
    )

    condition_rows = (
        db.query(
            models.CollectionEntry.condition,
            func.sum(models.CollectionEntry.quantity).label("count"),
            func.sum(value_expr).label("value"),
        )
        .select_from(models.CollectionEntry)
        .join(models.CollectionEntry.card)
        .filter(models.CollectionEntry.user_id == uid)
        .group_by(models.CollectionEntry.condition)
        .all()
    )

    foil_rows = (
        db.query(
            models.CollectionEntry.foil,
            func.sum(models.CollectionEntry.quantity).label("count"),
            func.sum(value_expr).label("value"),
        )
        .select_from(models.CollectionEntry)
        .join(models.CollectionEntry.card)
        .filter(models.CollectionEntry.user_id == uid)
        .group_by(models.CollectionEntry.foil)
        .all()
    )

    foil_count = normal_count = 0
    foil_value = normal_value = 0.0
    for row in foil_rows:
        if row.foil:
            foil_count = row.count
            foil_value = row.value or 0.0
        else:
            normal_count = row.count
            normal_value = row.value or 0.0

    top_sets = (
        db.query(
            models.Card.set_code,
            models.Card.set_name,
            func.sum(models.CollectionEntry.quantity).label("count"),
        )
        .select_from(models.CollectionEntry)
        .join(models.CollectionEntry.card)
        .filter(models.CollectionEntry.user_id == uid)
        .group_by(models.Card.set_code, models.Card.set_name)
        .order_by(func.sum(models.CollectionEntry.quantity).desc())
        .limit(5)
        .all()
    )

    color_rows = (
        db.query(models.Card.color_identity, models.CollectionEntry.quantity)
        .select_from(models.CollectionEntry)
        .join(models.CollectionEntry.card)
        .filter(models.CollectionEntry.user_id == uid)
        .all()
    )
    color_count = {}
    for color_identity, quantity in color_rows:
        colors = color_identity or ""
        if not colors:
            color_count["Colorless"] = color_count.get("Colorless", 0) + quantity
        else:
            for c in colors:
                name = {"W": "White", "U": "Blue", "B": "Black", "R": "Red", "G": "Green"}.get(c, c)
                color_count[name] = color_count.get(name, 0) + quantity

    type_rows = (
        db.query(models.Card.type_line, models.CollectionEntry.quantity)
        .select_from(models.CollectionEntry)
        .join(models.CollectionEntry.card)
        .filter(models.CollectionEntry.user_id == uid)
        .all()
    )
    type_count = {}
    type_keywords = ["Creature", "Instant", "Sorcery", "Enchantment", "Artifact", "Planeswalker", "Land", "Battle"]
    for type_line, quantity in type_rows:
        tl = type_line or ""
        matched = False
        for t in type_keywords:
            if t in tl:
                type_count[t] = type_count.get(t, 0) + quantity
                matched = True
                break
        if not matched:
            type_count["Other"] = type_count.get("Other", 0) + quantity

    top_card_rows = (
        db.query(
            models.Card.name,
            models.Card.set_name,
            models.Card.set_code,
            models.Card.collector_number,
            models.Card.image_uri,
            models.Card.price_usd,
            models.Card.price_usd_foil,
            models.Card.price_eur,
            models.Card.price_eur_foil,
            models.CollectionEntry.quantity,
            models.CollectionEntry.foil,
            models.CollectionEntry.condition,
        )
        .select_from(models.CollectionEntry)
        .join(models.CollectionEntry.card)
        .filter(models.CollectionEntry.user_id == uid)
        .all()
    )

    def row_value(r):
        foil_price   = getattr(r, foil_col_name)
        normal_price = getattr(r, normal_col_name)
        price = foil_price if (r.foil and foil_price) else normal_price
        return (price or 0) * r.quantity * CONDITION_MULTIPLIERS.get(r.condition, 1.0) * rate

    def row_unit_price(r):
        foil_price   = getattr(r, foil_col_name)
        normal_price = getattr(r, normal_col_name)
        base = foil_price if (r.foil and foil_price) else normal_price
        return (base * rate) if base is not None else None

    top_cards = [
        {
            "name":             r.name,
            "set_name":         r.set_name,
            "set_code":         r.set_code,
            "collector_number": r.collector_number,
            "image_uri":        r.image_uri,
            "quantity":         r.quantity,
            "foil":             r.foil,
            "condition":        r.condition,
            "price":            row_unit_price(r),
            "currency":         currency.upper(),
            "total_value":      round(row_value(r), 2),
        }
        for r in sorted(top_card_rows, key=row_value, reverse=True)[:10]
    ]

    return {
        "summary": {
            "total_cards":      total_cards,
            "unique_cards":     unique_cards,
            "total_value":      round(total_value, 2),
            "sets_represented": sets_represented,
            "foil_count":       foil_count,
            "normal_count":     normal_count,
            "foil_value":       round(foil_value, 2),
            "normal_value":     round(normal_value, 2),
        },
        "rarity":     [{"name": r.rarity or "unknown", "count": r.count, "value": round(r.value or 0, 2)} for r in sorted(rarity_rows, key=lambda r: r.rarity or "")],
        "colors":     [{"name": k, "count": v} for k, v in sorted(color_count.items(), key=lambda x: x[1], reverse=True)],
        "color_identity_pct": {
            k: round(v / sum(color_count.values()) * 100, 1)
            for k, v in color_count.items()
        } if color_count else {},
        "types":      [{"name": k, "count": v} for k, v in sorted(type_count.items(), key=lambda x: x[1], reverse=True)],
        "conditions": [{"name": r.condition or "Unknown", "count": r.count, "value": round(r.value or 0, 2)} for r in sorted(condition_rows, key=lambda r: r.condition or "")],
        "top_cards":  top_cards,
        "top_sets":   [{"set_code": r.set_code, "set_name": r.set_name, "count": r.count} for r in top_sets],
    }

@router.post("/import", response_model=ImportResult)
@limiter.shared_limit(IMPORT_RATE_LIMIT, scope="imports", key_func=user_or_ip_key)
def import_collection(
    request: Request,
    payload: ImportRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    lines = import_lines(payload.list_text)

    imported = 0
    skipped = 0
    errors = []

    for line in lines:
        if re.match(r'^(Sideboard|Commander|Mainboard|Maindeck|Deck|Land|Creature|Instant|Sorcery|Enchantment|Artifact|Planeswalker)s?$', line, re.IGNORECASE):
            continue

        match = re.match(
            r'^(\d+)x?\s+(.+?)(?:\s+\(([A-Z0-9]{2,6})\)(?:\s+(\S+))?)?$',
            line,
            re.IGNORECASE,
        )

        if not match:
            errors.append(f'Could not parse: "{line}"')
            skipped += 1
            continue

        quantity   = int(match.group(1))
        name       = match.group(2).strip()
        set_code   = match.group(3)
        col_number = match.group(4)

        try:
            card = None

            if set_code and col_number:
                url = f"https://api.scryfall.com/cards/{set_code.lower()}/{col_number}"
                r = scryfall_queue.get(url, priority=Priority.USER)
                if r is not None and r.status_code == 200:
                    card = scryfall_service._upsert_card(db, r.json())

            if not card:
                card = scryfall_service.get_card_by_name(name, db)

            if not card:
                errors.append(f'Card not found: "{name}"')
                skipped += 1
                continue

            existing = locations_service.find_matching_entry(
                db,
                user_id=current_user.id,
                card_id=card.id,
                foil=payload.foil,
                condition=payload.condition,
                language="en",
                location_id=None,
            )

            if existing:
                existing.quantity += quantity
                db.commit()
            else:
                entry = models.CollectionEntry(
                    user_id=current_user.id,
                    card_id=card.id,
                    quantity=quantity,
                    foil=payload.foil,
                    condition=payload.condition,
                    language="en",
                )
                db.add(entry)
                db.commit()

            imported += 1

        except Exception as e:
            logging.getLogger(__name__).error("Import error for %r: %s", name, e)
            errors.append(f'Could not import "{name}"')
            skipped += 1
            continue

    return {"imported": imported, "skipped": skipped, "errors": errors}


def _get_own_entry(entry_id: int, current_user, db: Session):
    entry = (
        db.query(models.CollectionEntry)
        .filter(
            models.CollectionEntry.id == entry_id,
            models.CollectionEntry.user_id == current_user.id,
        )
        .first()
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Collection entry not found")
    return entry


@router.post("/{entry_id}/photos/{side}", status_code=200)
async def upload_photo(
    entry_id: int,
    side: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if side not in VALID_SIDES:
        raise HTTPException(status_code=400, detail="Side must be 'front' or 'back'")

    _get_own_entry(entry_id, current_user, db)

    contents = await file.read(MAX_PHOTO_BYTES + 1)
    if len(contents) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413,
                            detail=f"Photos can be at most {MAX_PHOTO_BYTES // (1024 * 1024)} MB")
    ext = photo_files.image_extension(contents[:16])
    if ext is None:
        raise HTTPException(status_code=400,
                            detail=f"Photos must be {photo_files.SUPPORTED_TYPES} images")

    photos_dir = photo_files.photos_dir()
    os.makedirs(photos_dir, exist_ok=True)
    file_path = os.path.realpath(os.path.join(photos_dir, f"{entry_id}_{side}{ext}"))
    if not file_path.startswith(photos_dir + os.sep):
        raise HTTPException(status_code=400, detail="Invalid path")

    partial_path = file_path + ".part"
    with open(partial_path, "wb") as f:
        f.write(contents)
    os.replace(partial_path, file_path)

    existing = (
        db.query(models.CardPhoto)
        .filter_by(collection_entry_id=entry_id, side=side)
        .first()
    )
    replaced_path = None
    if existing:
        if existing.file_path != file_path:
            replaced_path = existing.file_path
        existing.file_path = file_path
    else:
        db.add(models.CardPhoto(
            collection_entry_id=entry_id,
            side=side,
            file_path=file_path,
        ))
    db.commit()
    if replaced_path:
        photo_files.remove_files([replaced_path])
    return {"side": side, "ok": True}


@router.delete("/{entry_id}/photos/{side}", status_code=204)
def delete_photo(
    entry_id: int,
    side: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if side not in VALID_SIDES:
        raise HTTPException(status_code=400, detail="Side must be 'front' or 'back'")

    _get_own_entry(entry_id, current_user, db)

    photo = (
        db.query(models.CardPhoto)
        .filter_by(collection_entry_id=entry_id, side=side)
        .first()
    )
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")

    photo_path = photo.file_path
    db.delete(photo)
    db.commit()
    photo_files.remove_files([photo_path])


@router.get("/{entry_id}/photos/{side}")
def get_photo(
    entry_id: int,
    side: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if side not in VALID_SIDES:
        raise HTTPException(status_code=400, detail="Side must be 'front' or 'back'")

    _get_own_entry(entry_id, current_user, db)

    photo = (
        db.query(models.CardPhoto)
        .filter_by(collection_entry_id=entry_id, side=side)
        .first()
    )
    if not photo or not os.path.exists(photo.file_path):
        raise HTTPException(status_code=404, detail="Photo not found")

    return FileResponse(photo.file_path)
