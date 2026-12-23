"""Loads every connector module in this folder, so adding a file is enough to add a connector."""

import importlib
import pkgutil

from app.analytics.connectors.base import REGISTRY, Connector, Context, get_connector

for _module in pkgutil.iter_modules(__path__):
    if _module.name != "base":
        importlib.import_module(f"{__name__}.{_module.name}")

__all__ = ["REGISTRY", "Connector", "Context", "get_connector"]
