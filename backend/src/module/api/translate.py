"""Translate external text for display in the web UI."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from module.security.api import get_current_user
from module.translate import translate

router = APIRouter(
    prefix="/translate", tags=["translate"], dependencies=[Depends(get_current_user)]
)


class TranslateRequest(BaseModel):
    texts: list[Annotated[str, Field(min_length=1, max_length=2000)]] = Field(
        min_length=1, max_length=50
    )
    target: Literal["ar", "en"]


@router.post("")
async def translate_texts(request: TranslateRequest) -> dict[str, list[str | None]]:
    return {"translations": await translate(request.texts, request.target)}
