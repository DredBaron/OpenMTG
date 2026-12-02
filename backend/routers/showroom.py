from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload
from database import get_db
from features import is_enabled, require_feature
import models
import schemas
import services.locations as locations_service


status_router = APIRouter(prefix="/showroom", tags=["showroom"])
router = APIRouter(
    prefix="/showroom",
    tags=["showroom"],
    dependencies=[Depends(require_feature("showroom_enabled"))],
)


@status_router.get("/status")
def showroom_status(db: Session = Depends(get_db)):
    return {"enabled": is_enabled(db, "showroom_enabled")}


def _shown_location(item, locations_on: bool) -> str | None:
    """A shared card's or deck's location name, only if its owner chose to show it."""
    if locations_on and item.showroom_show_location and item.location is not None:
        return item.location.name
    return None


@router.get("/display/{username}", response_model=schemas.ShowroomOut)
def get_showroom(username: str, db: Session = Depends(get_db)):
    slug = username.lower()
    user = db.query(models.User).filter(func.lower(models.User.username) == slug).first()
    if not user:
        raise HTTPException(status_code=404, detail="Showroom not found")
    locations_on = is_enabled(db, locations_service.FEATURE)

    raw_decks = (
        db.query(models.Deck)
        .options(joinedload(models.Deck.cards).joinedload(models.DeckCard.card),
                 joinedload(models.Deck.location))
        .filter(models.Deck.user_id == user.id, models.Deck.is_public == True)
        .order_by(models.Deck.name)
        .all()
    )

    decks = []
    for deck in raw_decks:
        commanders = [dc for dc in deck.cards if dc.is_commander]
        mainboard = [dc for dc in deck.cards if not dc.is_sideboard and not dc.is_commander]
        card_count = sum(dc.quantity for dc in mainboard)
        preview_cards = [
            schemas.ShowroomPreviewCard(scryfall_id=dc.card.scryfall_id, is_commander=True)
            for dc in commanders if dc.card.scryfall_id
        ] + [
            schemas.ShowroomPreviewCard(scryfall_id=dc.card.scryfall_id, is_commander=False)
            for dc in mainboard if dc.card.scryfall_id
        ]
        decks.append(schemas.ShowroomDeckOut(
            id=deck.id,
            name=deck.name,
            format=deck.format,
            description=deck.description,
            card_count=card_count,
            preview_cards=preview_cards,
            location_name=_shown_location(deck, locations_on),
        ))

    raw_cards = (
        db.query(models.CollectionEntry)
        .options(joinedload(models.CollectionEntry.card),
                 joinedload(models.CollectionEntry.location))
        .filter(
            models.CollectionEntry.user_id == user.id,
            models.CollectionEntry.in_showroom == True,
        )
        .all()
    )

    cards = [
        schemas.ShowroomCardOut(
            id=entry.id,
            name=entry.card.name,
            image_uri=entry.card.image_uri,
            foil=entry.foil,
            location_name=_shown_location(entry, locations_on),
        )
        for entry in raw_cards
    ]

    return schemas.ShowroomOut(decks=decks, cards=cards)


@router.get("/display/{username}/deck/{deck_id}", response_model=schemas.ShowroomDeckDetailOut)
def get_showroom_deck(username: str, deck_id: int, db: Session = Depends(get_db)):
    slug = username.lower()
    user = db.query(models.User).filter(func.lower(models.User.username) == slug).first()
    if not user:
        raise HTTPException(status_code=404, detail="Not found")

    deck = (
        db.query(models.Deck)
        .options(joinedload(models.Deck.cards).joinedload(models.DeckCard.card),
                 joinedload(models.Deck.location))
        .filter(
            models.Deck.id == deck_id,
            models.Deck.user_id == user.id,
            models.Deck.is_public == True,
        )
        .first()
    )
    if not deck:
        raise HTTPException(status_code=404, detail="Not found")
    out = schemas.ShowroomDeckDetailOut.model_validate(deck)
    out.location_name = _shown_location(deck, is_enabled(db, locations_service.FEATURE))
    return out
