"""Module: website_service. Add implementation here."""

from app.database.ids import ObjectId
from app.database.ids import InvalidId

from fastapi import HTTPException

from app.database.connection import get_database
from app.models.documents import create_website_document


def add_website(user_id, name, url):

    db = get_database()

    document = create_website_document(
        user_id=user_id,
        name=name,
        url=str(url)
    )

    result = db.websites.insert_one(document)

    document["id"] = str(result.inserted_id)

    return document


def get_user_websites(user_id):

    db = get_database()

    websites = list(
        db.websites.find({
            "user_id": user_id
        }).sort("created_at", -1)
    )

    for website in websites:
        website["id"] = str(website.pop("_id"))

    return websites


def get_website_by_id(website_id, user_id):

    db = get_database()

    try:
        object_id = ObjectId(website_id)
    except (InvalidId, TypeError):
        raise HTTPException(
            status_code=400,
            detail="Invalid website ID"
        )

    website = db.websites.find_one({
        "_id": object_id,
        "user_id": user_id
    })

    if not website:
        raise HTTPException(
            status_code=404,
            detail="Website not found"
        )

    website["id"] = str(website.pop("_id"))

    return website
