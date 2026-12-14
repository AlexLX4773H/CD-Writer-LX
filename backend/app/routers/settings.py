from __future__ import annotations

from fastapi import APIRouter, Depends

from app.db.store import SettingsPublicResponse, SettingsUpdateRequest
from app.deps import AppContainer, get_container

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=SettingsPublicResponse)
def get_settings(container: AppContainer = Depends(get_container)) -> SettingsPublicResponse:
    return container.store.get_public_settings()


@router.put("", response_model=SettingsPublicResponse)
def update_settings(
    payload: SettingsUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> SettingsPublicResponse:
    container.store.update_settings(payload)
    return container.store.get_public_settings()
