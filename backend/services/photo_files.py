import logging
import os
import shutil

from sqlalchemy.orm import Session

import models

logger = logging.getLogger(__name__)

SUPPORTED_TYPES = "JPEG, PNG or WebP"


def photos_dir() -> str:
    return os.path.realpath(os.path.join(os.environ.get("UPLOADS_PATH", "/data/uploads"), "card_photos"))


def image_extension(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    return None


def entry_photo_paths(entry: models.CollectionEntry) -> list[str]:
    return [photo.file_path for photo in entry.photos]


def user_photo_paths(db: Session, user_id: int) -> list[str]:
    rows = (
        db.query(models.CardPhoto.file_path)
        .join(models.CollectionEntry, models.CardPhoto.collection_entry_id == models.CollectionEntry.id)
        .filter(models.CollectionEntry.user_id == user_id)
        .all()
    )
    return [path for (path,) in rows]


def copy_for_entry(path: str, entry_id: int, side: str) -> str:
    new_path = os.path.join(photos_dir(), f"{entry_id}_{side}{os.path.splitext(path)[1]}")
    try:
        shutil.copyfile(path, new_path)
    except OSError as exc:
        logger.warning("Could not copy photo file %s: %s", path, exc)
        return path
    return new_path


def remove_files(paths) -> None:
    base = photos_dir()
    for path in paths:
        real = os.path.realpath(path)
        if not real.startswith(base + os.sep):
            logger.warning("Not deleting photo file outside %s: %s", base, path)
            continue
        try:
            os.remove(real)
        except FileNotFoundError:
            pass
        except OSError as exc:
            logger.warning("Could not delete photo file %s: %s", path, exc)
