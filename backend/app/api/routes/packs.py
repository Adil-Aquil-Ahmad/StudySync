"""Content packs, loaded by the desktop shell (see app/services/pack_service.py)."""
import hmac
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.services import pack_service

router = APIRouter(prefix="/packs", tags=["packs"])


def _desktop_only(x_studysync_desktop: str = Header(default="")) -> None:
    expected = get_settings().studysync_desktop_token
    if not expected or not hmac.compare_digest(x_studysync_desktop, expected):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the desktop app can load packs.")


class PackPath(BaseModel):
    path: str


def _existing_pack(path: str) -> Path:
    pack = Path(path)
    if pack.suffix != pack_service.PACK_SUFFIX or not pack.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No content pack at that path.")
    return pack


@router.post("/inspect", dependencies=[Depends(_desktop_only)])
def inspect(payload: PackPath) -> dict:
    try:
        return pack_service.read_manifest(_existing_pack(payload.path))
    except (ValueError, KeyError, OSError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Not a usable pack: {exc}")


@router.post("/import", dependencies=[Depends(_desktop_only)])
async def load(payload: PackPath, db: Session = Depends(get_db)) -> dict:
    from app.api.routes.books import BOOK_STORAGE_DIR

    pack = _existing_pack(payload.path)
    try:
        result = await run_in_threadpool(
            pack_service.import_pack, db, pack, BOOK_STORAGE_DIR, pack_service.desktop_lock_settings()
        )
    except (ValueError, KeyError, OSError) as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Could not load the pack: {exc}")
    return result.__dict__
