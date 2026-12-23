"""Module: website_schema. Add implementation here."""

from pydantic import BaseModel, HttpUrl, Field


class WebsiteCreate(BaseModel):

    name: str = Field(
        min_length=2,
        max_length=100
    )

    url: HttpUrl


class WebsiteResponse(BaseModel):

    id: str

    name: str

    url: str

    status: str
