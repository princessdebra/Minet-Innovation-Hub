"""Clean text people type before it is stored.

React shows stored text as plain text, so markup in it is harmless on screen. It is still
removed on the way in, so it can never reach an email, an export or a page that is not React.
"""
import re

from pydantic import BaseModel, ConfigDict, field_validator

CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")      # keeps tab and line breaks
TAG = re.compile(r"</?[A-Za-z!][^>]*>?")                      # <script>, </b>, <img onerror=...
ACTIVE = re.compile(r"(?i)\b(?:javascript|vbscript)\s*:")


def clean_text(value: str) -> str:
    value = CONTROL.sub("", value)
    value = TAG.sub("", value)
    return ACTIVE.sub("", value)


class CleanModel(BaseModel):
    """A request body that cleans every string and refuses fields it does not define."""
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def _clean(cls, value):
        return clean_text(value) if isinstance(value, str) else value
