"""Module: wordpress_client. Add implementation here."""

import httpx

from app.config.settings import settings


def update_wordpress_page(
    wordpress_url: str,
    page_id: int,
    title: str = None,
    content: str = None
):

    if not settings.WORDPRESS_USERNAME:
        raise RuntimeError(
            "WordPress username is missing"
        )

    if not settings.WORDPRESS_APPLICATION_PASSWORD:
        raise RuntimeError(
            "WordPress application password is missing"
        )

    endpoint = (
        wordpress_url.rstrip("/")
        + f"/wp-json/wp/v2/pages/{page_id}"
    )

    payload = {}

    if title is not None:
        payload["title"] = title

    if content is not None:
        payload["content"] = content

    response = httpx.post(
        endpoint,
        json=payload,
        auth=(
            settings.WORDPRESS_USERNAME,
            settings.WORDPRESS_APPLICATION_PASSWORD
        ),
        timeout=20
    )

    response.raise_for_status()

    return response.json()
