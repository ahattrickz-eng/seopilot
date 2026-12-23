"""Module: fix_schema. Add implementation here."""

from pydantic import BaseModel, Field


class GenerateFixRequest(BaseModel):

    website_id: str = Field(min_length=1)


class FixResponse(BaseModel):

    id: str

    website_id: str

    issue_title: str

    before: str = ""

    after: str = ""

    description: str = ""

    status: str = "pending"
