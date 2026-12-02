"""Locations: each user's binders, boxes and other places for cards and decks. Off by default.

A collection entry is unique per printing, foil, condition, language and location. An edit or a
location deletion that would leave two identical entries merges them into one instead."""
from unittest.mock import patch

import pytest
from sqlalchemy import text

import models
import services.settings as settings_service
from conftest import TestingSessionLocal, auth_headers, make_card, make_user

JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture()
def locations_on(db):
    settings_service.set_value(db, "locations_enabled", "true")


@pytest.fixture()
def photos(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOADS_PATH", str(tmp_path))
    return tmp_path / "card_photos"


def _location(client, user, name="Trade Binder", kind="binder", **extra):
    r = client.post("/locations", json={"name": name, "kind": kind, **extra}, headers=auth_headers(user))
    assert r.status_code == 201, r.text
    return r.json()


def _entry(db, user, card, quantity=1, condition="NM", location_id=None, **extra):
    entry = models.CollectionEntry(user_id=user.id, card_id=card.id, quantity=quantity,
                                   condition=condition, location_id=location_id, **extra)
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def _deck(db, user, **extra):
    deck = models.Deck(user_id=user.id, name="Burn", **extra)
    db.add(deck)
    db.commit()
    db.refresh(deck)
    return deck


def _entries(db, user):
    db.expire_all()
    return (db.query(models.CollectionEntry).filter_by(user_id=user.id)
            .order_by(models.CollectionEntry.id).all())


def _upload(client, user, entry_id, content, side="front"):
    r = client.post(f"/collection/{entry_id}/photos/{side}",
                    files={"file": ("card.jpg", content, "image/jpeg")}, headers=auth_headers(user))
    assert r.status_code == 200, r.text


def _add_card(client, headers, card, **payload):
    with patch("services.scryfall.get_card_by_scryfall_id", return_value=card):
        return client.post("/collection", json={"scryfall_id": card.scryfall_id, **payload}, headers=headers)


def _files(directory):
    return sorted(p.name for p in directory.iterdir()) if directory.exists() else []


class TestFeatureToggle:
    def test_off_by_default(self, client, regular_headers):
        assert client.get("/locations/status").json() == {"enabled": False}
        assert client.get("/locations", headers=regular_headers).status_code == 403
        assert client.get("/locations/types", headers=regular_headers).status_code == 403

    def test_admin_can_enable(self, client, admin_headers, regular_headers):
        r = client.patch("/admin/settings", json={"locations_enabled": True}, headers=admin_headers)
        assert r.status_code == 200
        assert r.json()["locations_enabled"] == "true"
        assert client.get("/locations/status").json() == {"enabled": True}
        assert client.get("/locations", headers=regular_headers).json() == []

    def test_disabling_keeps_locations_and_assignments(self, client, db, regular_user, regular_headers,
                                                      admin_headers, locations_on):
        loc = _location(client, regular_user)
        entry = _entry(db, regular_user, make_card(db), location_id=loc["id"])

        client.patch("/admin/settings", json={"locations_enabled": False}, headers=admin_headers)
        # Editing other fields while the feature is off leaves the location alone.
        r = client.patch(f"/collection/{entry.id}", json={"quantity": 2}, headers=regular_headers)
        assert (r.status_code, r.json()["location_id"]) == (200, loc["id"])

        client.patch("/admin/settings", json={"locations_enabled": True}, headers=admin_headers)
        assert [l["name"] for l in client.get("/locations", headers=regular_headers).json()] == ["Trade Binder"]

    def test_location_fields_refused_while_disabled(self, client, db, regular_user, regular_headers):
        card = make_card(db)
        entry = _entry(db, regular_user, card)
        deck = _deck(db, regular_user)

        assert _add_card(client, regular_headers, card, location_id=1).status_code == 403
        for body in ({"location_id": None}, {"showroom_show_location": True}):
            assert client.patch(f"/collection/{entry.id}", json=body, headers=regular_headers).status_code == 403
            assert client.patch(f"/decks/{deck.id}", json=body, headers=regular_headers).status_code == 403
        r = client.post("/decks", json={"name": "Burn", "location_id": 1}, headers=regular_headers)
        assert r.status_code == 403


class TestLocationCrud:
    def test_create_list_and_counts(self, client, db, regular_user, regular_headers, locations_on):
        binder = _location(client, regular_user, "Trade Binder", "binder")
        box = _location(client, regular_user, "bulk box", "box", notes="  Under the desk ")
        assert (box["type_label"], box["notes"]) == ("Box", "Under the desk")

        card = make_card(db)
        _entry(db, regular_user, card, quantity=3, location_id=binder["id"])
        _entry(db, regular_user, card, quantity=2, condition="LP", location_id=binder["id"])
        _deck(db, regular_user, location_id=box["id"])

        listed = client.get("/locations", headers=regular_headers).json()
        assert [(l["name"], l["type_label"], l["card_count"], l["deck_count"]) for l in listed] == [
            ("bulk box", "Box", 0, 1),
            ("Trade Binder", "Binder", 5, 0),
        ]

    def test_every_built_in_type(self, client, regular_user, locations_on):
        labels = [_location(client, regular_user, kind, kind)["type_label"]
                  for kind in ("binder", "box", "display_case", "bag", "deck")]
        assert labels == ["Binder", "Box", "Display Case", "Bag", "Deck"]

    def test_names_are_unique_per_user_ignoring_case(self, client, db, regular_user, regular_headers,
                                                    locations_on):
        _location(client, regular_user, "Trade Binder")
        r = client.post("/locations", json={"name": "trade binder", "kind": "box"}, headers=regular_headers)
        assert r.status_code == 409
        other = make_user(db, username="other", email="other@example.com")
        _location(client, other, "Trade Binder")

    def test_rename_change_type_and_notes(self, client, regular_user, regular_headers, locations_on):
        loc = _location(client, regular_user, "Binder 1", notes="red cards")
        url = f"/locations/{loc['id']}"

        r = client.patch(url, json={"name": "Red Binder", "kind": "display_case"}, headers=regular_headers)
        assert r.status_code == 200
        assert (r.json()["name"], r.json()["type_label"], r.json()["notes"]) == ("Red Binder", "Display Case", "red cards")
        assert client.patch(url, json={"notes": ""}, headers=regular_headers).json()["notes"] is None
        # Changing only the case of its own name is not a clash.
        assert client.patch(url, json={"name": "RED BINDER"}, headers=regular_headers).status_code == 200

    def test_rejects_unknown_type_and_blank_name(self, client, regular_headers, locations_on):
        assert client.post("/locations", json={"name": "Shelf", "kind": "shelf"}, headers=regular_headers).status_code == 422
        assert client.post("/locations", json={"name": "   ", "kind": "box"}, headers=regular_headers).status_code == 422

    def test_other_users_locations_are_out_of_reach(self, client, db, regular_user, regular_headers,
                                                   locations_on):
        other = make_user(db, username="other", email="other@example.com")
        theirs = _location(client, other, "Their Binder")
        card = make_card(db)
        entry = _entry(db, regular_user, card)
        deck = _deck(db, regular_user)

        assert client.get("/locations", headers=regular_headers).json() == []
        assert client.patch(f"/locations/{theirs['id']}", json={"name": "Mine"}, headers=regular_headers).status_code == 404
        assert client.delete(f"/locations/{theirs['id']}", headers=regular_headers).status_code == 404
        assert _add_card(client, regular_headers, card, location_id=theirs["id"]).status_code == 404
        body = {"location_id": theirs["id"]}
        assert client.patch(f"/collection/{entry.id}", json=body, headers=regular_headers).status_code == 404
        assert client.patch(f"/decks/{deck.id}", json=body, headers=regular_headers).status_code == 404
        assert client.post("/decks", json={"name": "Burn", **body}, headers=regular_headers).status_code == 404


class TestCustomTypes:
    def test_custom_type_labels_its_locations(self, client, regular_user, regular_headers, locations_on):
        r = client.post("/locations/types", json={"name": "Card House"}, headers=regular_headers)
        assert r.status_code == 201
        type_id = r.json()["id"]

        loc = _location(client, regular_user, "Hallway", "custom", custom_type_id=type_id)
        assert loc["type_label"] == "Card House"
        assert client.get("/locations/types", headers=regular_headers).json() == [
            {"id": type_id, "name": "Card House", "location_count": 1},
        ]

    def test_names_must_not_clash(self, client, regular_headers, locations_on):
        assert client.post("/locations/types", json={"name": "display case"}, headers=regular_headers).status_code == 409
        client.post("/locations/types", json={"name": "Card House"}, headers=regular_headers)
        assert client.post("/locations/types", json={"name": "card house"}, headers=regular_headers).status_code == 409

    def test_custom_location_needs_own_type(self, client, db, regular_headers, locations_on):
        other = make_user(db, username="other", email="other@example.com")
        theirs = client.post("/locations/types", json={"name": "Tote"}, headers=auth_headers(other)).json()

        body = {"name": "Garage", "kind": "custom", "custom_type_id": theirs["id"]}
        assert client.post("/locations", json=body, headers=regular_headers).status_code == 404
        assert client.post("/locations", json={"name": "Garage", "kind": "custom"}, headers=regular_headers).status_code == 422
        assert client.delete(f"/locations/types/{theirs['id']}", headers=regular_headers).status_code == 404

    def test_type_in_use_cannot_be_deleted(self, client, regular_user, regular_headers, locations_on):
        type_id = client.post("/locations/types", json={"name": "Tote"}, headers=regular_headers).json()["id"]
        loc = _location(client, regular_user, "Garage", "custom", custom_type_id=type_id)

        r = client.delete(f"/locations/types/{type_id}", headers=regular_headers)
        assert r.status_code == 409
        assert r.json()["detail"].startswith("1 location uses this type")

        r = client.patch(f"/locations/{loc['id']}", json={"kind": "box"}, headers=regular_headers)
        assert (r.json()["type_label"], r.json()["custom_type_id"]) == ("Box", None)
        assert client.delete(f"/locations/types/{type_id}", headers=regular_headers).status_code == 204
        assert client.get("/locations/types", headers=regular_headers).json() == []


class TestCollectionLocations:
    def test_add_card_keeps_one_entry_per_location(self, client, db, regular_user, regular_headers,
                                                   locations_on):
        binder = _location(client, regular_user)
        card = make_card(db)

        in_binder = _add_card(client, regular_headers, card, quantity=2, location_id=binder["id"]).json()
        unassigned = _add_card(client, regular_headers, card, quantity=2).json()
        assert in_binder["id"] != unassigned["id"]
        assert (in_binder["location_id"], unassigned["location_id"]) == (binder["id"], None)

        again = _add_card(client, regular_headers, card, quantity=2, location_id=binder["id"])
        assert (again.status_code, again.json()["id"], again.json()["quantity"]) == (200, in_binder["id"], 4)

    def test_edit_sets_keeps_and_clears_location(self, client, db, regular_user, regular_headers, locations_on):
        binder = _location(client, regular_user)
        entry = _entry(db, regular_user, make_card(db))
        url = f"/collection/{entry.id}"

        assert client.patch(url, json={"location_id": binder["id"]}, headers=regular_headers).json()["location_id"] == binder["id"]
        assert client.patch(url, json={"notes": "mint"}, headers=regular_headers).json()["location_id"] == binder["id"]
        assert client.patch(url, json={"location_id": None}, headers=regular_headers).json()["location_id"] is None

    def test_moving_onto_identical_copies_merges(self, client, db, regular_user, regular_headers,
                                                locations_on, photos):
        binder = _location(client, regular_user, "Binder")
        box = _location(client, regular_user, "Box", "box")
        card = make_card(db)
        moving = _entry(db, regular_user, card, quantity=2, location_id=binder["id"], notes="from binder")
        staying = _entry(db, regular_user, card, quantity=3, location_id=box["id"], notes="from box")
        _upload(client, regular_user, moving.id, JPEG, "front")
        _upload(client, regular_user, moving.id, PNG, "back")
        _upload(client, regular_user, staying.id, JPEG, "front")

        r = client.patch(f"/collection/{moving.id}", json={"location_id": box["id"]}, headers=regular_headers)
        assert r.status_code == 200
        body = r.json()
        assert (body["id"], body["quantity"], body["notes"], body["location_id"]) == (staying.id, 5, "from box", box["id"])
        assert sorted(p["side"] for p in body["photos"]) == ["back", "front"]
        assert [e.id for e in _entries(db, regular_user)] == [staying.id]
        # The moved back photo is renamed for the kept entry; the duplicate front photo is gone.
        assert _files(photos) == [f"{staying.id}_back.png", f"{staying.id}_front.jpg"]
        assert client.get(f"/collection/{staying.id}/photos/back", headers=regular_headers).content == PNG

    def test_condition_edit_onto_existing_copies_merges(self, client, db, regular_user, regular_headers):
        # Used to fail with a 500 from the unique constraint. Needs no Locations feature.
        card = make_card(db)
        nm = _entry(db, regular_user, card, quantity=1, condition="NM")
        lp = _entry(db, regular_user, card, quantity=2, condition="LP")

        r = client.patch(f"/collection/{nm.id}", json={"condition": "LP"}, headers=regular_headers)
        assert (r.status_code, r.json()["id"], r.json()["quantity"]) == (200, lp.id, 3)
        assert [e.id for e in _entries(db, regular_user)] == [lp.id]

    def test_import_adds_to_unassigned_copies_only(self, client, db, regular_user, regular_headers, locations_on):
        binder = _location(client, regular_user)
        card = make_card(db)
        located = _entry(db, regular_user, card, quantity=4, location_id=binder["id"])

        with patch("services.scryfall.get_card_by_name", return_value=card):
            r = client.post("/collection/import", json={"list_text": "2 Lightning Bolt"}, headers=regular_headers)
        assert r.json()["imported"] == 1
        assert [(e.id == located.id, e.quantity, e.location_id) for e in _entries(db, regular_user)] == [
            (True, 4, binder["id"]),
            (False, 2, None),
        ]

    def test_traded_cards_join_receivers_unassigned_copies(self, client, db, locations_on):
        alice = make_user(db, username="alice", email="alice@example.com")
        bob = make_user(db, username="bob", email="bob@example.com")
        bolt = make_card(db, scryfall_id="bolt", name="Lightning Bolt")
        island = make_card(db, scryfall_id="island", name="Island")
        alice_box = _location(client, alice, "Alice's Box", "box")
        bob_binder = _location(client, bob, "Bob's Binder")
        alice_bolt = _entry(db, alice, bolt, quantity=4, location_id=alice_box["id"])
        bob_island = _entry(db, bob, island, quantity=10)
        bob_binder_bolt = _entry(db, bob, bolt, quantity=1, location_id=bob_binder["id"])
        bob_loose_bolt = _entry(db, bob, bolt, quantity=1)

        r = client.post("/trades", headers=auth_headers(alice), json={
            "counterpart_username": "bob",
            "items": [{"collection_entry_id": alice_bolt.id, "quantity": 2}],
        })
        trade_id = r.json()["id"]
        client.put(f"/trades/{trade_id}/items", headers=auth_headers(bob), json={
            "items": [{"collection_entry_id": bob_island.id, "quantity": 1}],
        })
        client.post(f"/trades/{trade_id}/confirm", headers=auth_headers(alice))
        assert client.post(f"/trades/{trade_id}/confirm", headers=auth_headers(bob)).json()["status"] == "accepted"

        db.expire_all()
        assert db.get(models.CollectionEntry, bob_loose_bolt.id).quantity == 3
        assert db.get(models.CollectionEntry, bob_binder_bolt.id).quantity == 1
        sender = db.get(models.CollectionEntry, alice_bolt.id)
        assert (sender.quantity, sender.location_id) == (2, alice_box["id"])
        received = db.query(models.CollectionEntry).filter_by(user_id=alice.id, card_id=island.id).one()
        assert (received.quantity, received.location_id) == (1, None)


class TestDeletingLocations:
    def test_cards_and_decks_become_unassigned(self, client, db, regular_user, regular_headers,
                                               locations_on, photos):
        binder = _location(client, regular_user)
        bolt = make_card(db)
        island = make_card(db, scryfall_id="island", name="Island")
        merging = _entry(db, regular_user, bolt, quantity=2, location_id=binder["id"], showroom_show_location=True)
        loose = _entry(db, regular_user, bolt, quantity=1, notes="loose")
        moving = _entry(db, regular_user, island, quantity=5, location_id=binder["id"], showroom_show_location=True)
        _upload(client, regular_user, merging.id, JPEG)
        _upload(client, regular_user, loose.id, JPEG)
        deck = _deck(db, regular_user, location_id=binder["id"], showroom_show_location=True)

        assert client.delete(f"/locations/{binder['id']}", headers=regular_headers).status_code == 204

        entries = {e.id: e for e in _entries(db, regular_user)}
        assert set(entries) == {loose.id, moving.id}
        assert (entries[loose.id].quantity, entries[loose.id].notes, entries[loose.id].location_id) == (3, "loose", None)
        assert (entries[moving.id].location_id, entries[moving.id].showroom_show_location) == (None, False)
        deck = db.get(models.Deck, deck.id)
        assert (deck.location_id, deck.showroom_show_location) == (None, False)
        assert _files(photos) == [f"{loose.id}_front.jpg"]
        assert client.get("/locations", headers=regular_headers).json() == []

    def test_deleting_a_user_removes_their_locations(self, client, db, admin_headers, locations_on):
        leaver = make_user(db, username="leaver", email="leaver@example.com")
        type_id = client.post("/locations/types", json={"name": "Tote"}, headers=auth_headers(leaver)).json()["id"]
        loc = _location(client, leaver, "Garage", "custom", custom_type_id=type_id)
        _entry(db, leaver, make_card(db), location_id=loc["id"])
        _deck(db, leaver, location_id=loc["id"])

        # Enforce foreign keys, as production SQLite does, so delete order matters.
        db.commit()
        db.execute(text("PRAGMA foreign_keys=ON"))
        try:
            assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1
            assert client.delete(f"/admin/users/{leaver.id}", headers=admin_headers).status_code == 204
        finally:
            db.commit()
            db.execute(text("PRAGMA foreign_keys=OFF"))

        assert db.query(models.Location).count() == 0
        assert db.query(models.CustomLocationType).count() == 0
        assert db.query(models.CollectionEntry).count() == 0


class TestDeckLocations:
    def test_create_update_and_clear(self, client, regular_user, regular_headers, locations_on):
        box = _location(client, regular_user, "Deck Box", "box")

        r = client.post("/decks", json={"name": "Burn", "location_id": box["id"]}, headers=regular_headers)
        assert (r.status_code, r.json()["location_id"]) == (201, box["id"])
        deck_id = r.json()["id"]
        assert client.get("/decks", headers=regular_headers).json()[0]["location_id"] == box["id"]
        assert client.get(f"/decks/{deck_id}", headers=regular_headers).json()["location_id"] == box["id"]

        url = f"/decks/{deck_id}"
        assert client.patch(url, json={"name": "Big Burn"}, headers=regular_headers).json()["location_id"] == box["id"]
        assert client.patch(url, json={"location_id": None}, headers=regular_headers).json()["location_id"] is None

    def test_import_into_a_location(self, client, db, regular_user, regular_headers, locations_on, monkeypatch):
        monkeypatch.setattr("routers.decks.SessionLocal", TestingSessionLocal)
        box = _location(client, regular_user, "Deck Box", "box")

        with patch("services.scryfall.get_card_by_name", return_value=make_card(db)):
            r = client.post("/decks/import", json={"name": "Burn", "list_text": "4 Lightning Bolt",
                                                   "location_id": box["id"]}, headers=regular_headers)
        assert '"type": "done"' in r.text
        db.expire_all()
        assert db.query(models.Deck).one().location_id == box["id"]

    def test_import_into_someone_elses_location_is_refused_up_front(self, client, db, regular_headers, locations_on):
        other = make_user(db, username="other", email="other@example.com")
        theirs = _location(client, other, "Their Box", "box")
        r = client.post("/decks/import", json={"name": "Burn", "list_text": "4 Lightning Bolt",
                                               "location_id": theirs["id"]}, headers=regular_headers)
        assert r.status_code == 404
        assert db.query(models.Deck).count() == 0


class TestShowroomLocation:
    def test_location_shown_only_where_owner_opts_in(self, client, db, regular_user, regular_headers,
                                                     admin_headers, locations_on):
        binder = _location(client, regular_user, "Display Binder")
        entry = _entry(db, regular_user, make_card(db), location_id=binder["id"], in_showroom=True)
        deck = _deck(db, regular_user, is_public=True, location_id=binder["id"])

        def shown():
            room = client.get("/showroom/display/testuser").json()
            deck_view = client.get(f"/showroom/display/testuser/deck/{deck.id}").json()
            assert "location_id" not in deck_view
            return room["cards"][0]["location_name"], room["decks"][0]["location_name"], deck_view["location_name"]

        assert shown() == (None, None, None)

        body = {"showroom_show_location": True}
        assert client.patch(f"/collection/{entry.id}", json=body, headers=regular_headers).status_code == 200
        assert client.patch(f"/decks/{deck.id}", json=body, headers=regular_headers).status_code == 200
        assert shown() == ("Display Binder", "Display Binder", "Display Binder")

        client.patch("/admin/settings", json={"locations_enabled": False}, headers=admin_headers)
        assert shown() == (None, None, None)
