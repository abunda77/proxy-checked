from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


VALIDATION_STATUS_UNCHECKED = "unchecked"
VALIDATION_STATUS_VALID = "valid"
VALIDATION_STATUS_INVALID = "invalid"


@dataclass(slots=True)
class ProxyRecord:
    host: str
    port: int
    protocol: str
    country: str
    anonymity: str
    status: str = VALIDATION_STATUS_UNCHECKED
    response_time_ms: int | None = None
    detected_ip: str | None = None
    error_message: str | None = None
    last_checked_at: datetime | None = None

    @property
    def address(self) -> str:
        return f"{self.host}:{self.port}"

    def matches_query(self, query: str) -> bool:
        normalized = query.strip().lower()
        if not normalized:
            return True
        haystacks = (
            self.host.lower(),
            self.address.lower(),
            self.country.lower(),
            self.protocol.lower(),
            self.anonymity.lower(),
        )
        return any(normalized in value for value in haystacks)

