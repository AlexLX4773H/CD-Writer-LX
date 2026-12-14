from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ColorPair(BaseModel):
    fill_rgba: list[int]
    outline_rgba: list[int]
    swatches: list[list[int]] = Field(default_factory=list)


class PhotoLayer(BaseModel):
    slot_id: str
    role: Literal["background", "logo"]
    side: Literal["full", "left", "right", "multi"] = "full"
    franchise_id: str
    image_path: str
    filename: str
    originalsize: list[int]
    center: list[float]
    scale: float
    zindex: int
    frame_index: int | None = None


class TextLayer(BaseModel):
    layer_id: str
    side: Literal["full", "left", "right"] = "full"
    franchise_id: str | None = None
    content: str
    font_name: str = "Pristina"
    font_size: float = 20.0
    color: list[int] = Field(default_factory=lambda: [255, 255, 255, 255])
    bold: bool = True
    outline: bool = True
    outline_color: list[int] = Field(default_factory=lambda: [20, 20, 24, 255])
    center: list[float] = Field(default_factory=lambda: [0.0, 283.0])
    size: list[int] = Field(default_factory=lambda: [425, 141])
    scale: float = 1.0
    zindex: int = 1002


class CoverConfig(BaseModel):
    disc_index: int
    template_id: Literal["DL_001", "DL_007", "DL_COLLAGE"] = "DL_001"
    featured_franchise_ids: list[str] = Field(default_factory=list)
    photos: list[PhotoLayer] = Field(default_factory=list)
    messages: list[TextLayer] = Field(default_factory=list)
    swatches_by_side: dict[str, list[list[int]]] = Field(default_factory=dict)
