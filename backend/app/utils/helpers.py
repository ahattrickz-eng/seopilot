"""Module: helpers. Add implementation here."""

from app.database.ids import ObjectId


def serialize_document(document: dict):

    if not document:
        return None

    document["id"] = str(document.pop("_id"))

    return document


def is_valid_object_id(value: str) -> bool:

    return ObjectId.is_valid(value)
