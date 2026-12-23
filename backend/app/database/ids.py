"""Record ids and database errors for the MySQL document store.

``ObjectId`` keeps the 24-hex-character id format every stored record and URL
already uses (4-byte timestamp + 5 random bytes + 3-byte counter), so existing
MySQL rows, links and API clients keep working unchanged.
"""

from __future__ import annotations

import binascii
import os
import random
import re
import struct
import threading
import time
from datetime import datetime, timezone
from typing import Any

_HEX24 = re.compile(r"^[0-9a-fA-F]{24}$")


class InvalidId(ValueError):
    """Raised when a value is not a valid 24-character hex record id."""


class DuplicateKeyError(Exception):
    """Raised when a write would break a UNIQUE index in MySQL."""

    def __init__(self, message: str = "Duplicate key", code: int | None = 11000, details: Any = None):
        super().__init__(message)
        self.code = code
        self.details = details


class ReturnDocument:
    """Which version ``find_one_and_update`` returns."""

    BEFORE = False
    AFTER = True


class ObjectId:
    __slots__ = ("_id",)

    _lock = threading.Lock()
    _counter = random.randint(0, 0xFFFFFF)
    _random = os.urandom(5)
    _pid = os.getpid()

    def __init__(self, oid: "str | bytes | ObjectId | None" = None):
        if oid is None:
            self._id = self._generate()
        elif isinstance(oid, ObjectId):
            self._id = oid._id
        elif isinstance(oid, str):
            if not _HEX24.match(oid):
                raise InvalidId(f"{oid!r} is not a valid ObjectId, it must be a 24-character hex string")
            self._id = bytes.fromhex(oid)
        elif isinstance(oid, (bytes, bytearray)):
            if len(oid) != 12:
                raise InvalidId(f"{oid!r} is not a valid ObjectId, it must be 12 bytes")
            self._id = bytes(oid)
        else:
            raise TypeError(f"id must be an instance of (str, bytes, ObjectId), not {type(oid)}")

    @classmethod
    def _generate(cls) -> bytes:
        with cls._lock:
            if os.getpid() != cls._pid:  # new random part after a fork
                cls._pid = os.getpid()
                cls._random = os.urandom(5)
            cls._counter = (cls._counter + 1) % 0x1000000
            counter = cls._counter
        return struct.pack(">I", int(time.time()) & 0xFFFFFFFF) + cls._random + counter.to_bytes(3, "big")

    @classmethod
    def is_valid(cls, oid: Any) -> bool:
        if not oid:
            return False
        try:
            cls(oid)
            return True
        except (InvalidId, TypeError):
            return False

    @property
    def binary(self) -> bytes:
        return self._id

    @property
    def generation_time(self) -> datetime:
        return datetime.fromtimestamp(struct.unpack(">I", self._id[:4])[0], tz=timezone.utc)

    def __str__(self) -> str:
        return binascii.hexlify(self._id).decode("ascii")

    def __repr__(self) -> str:
        return f"ObjectId('{self}')"

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, ObjectId) and self._id == other._id

    def __ne__(self, other: Any) -> bool:
        return not self == other

    def __lt__(self, other: "ObjectId") -> bool:
        if not isinstance(other, ObjectId):
            return NotImplemented
        return self._id < other._id

    def __le__(self, other: "ObjectId") -> bool:
        if not isinstance(other, ObjectId):
            return NotImplemented
        return self._id <= other._id

    def __gt__(self, other: "ObjectId") -> bool:
        if not isinstance(other, ObjectId):
            return NotImplemented
        return self._id > other._id

    def __ge__(self, other: "ObjectId") -> bool:
        if not isinstance(other, ObjectId):
            return NotImplemented
        return self._id >= other._id

    def __hash__(self) -> int:
        return hash(self._id)
