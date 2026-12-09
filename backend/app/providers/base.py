from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class ProviderError(Exception):
    """Generic provider failure (shown to the user)."""


class CreditError(ProviderError):
    """Billing / out-of-credits. The runner falls back to the mock provider."""


@dataclass
class JobStatus:
    state: str  # queued | running | succeeded | failed
    progress: float = 0.0
    message: str = ""


@dataclass
class OutputFile:
    filename: str
    data: bytes
    kind: str = "video"
    meta: dict = field(default_factory=dict)


class Provider(ABC):
    name = "base"
    label = "Base"
    expensive = False  # expensive providers require approval before a run

    @abstractmethod
    def available(self) -> tuple[bool, str]:
        """(ok, reason-if-not)"""

    def upload(self, filename: str, data: bytes) -> str:
        """Upload an input file; return the name to reference in the workflow."""
        return filename

    @abstractmethod
    def submit(self, api: dict, ctx: dict) -> str: ...

    @abstractmethod
    def status(self, job_id: str) -> JobStatus: ...

    @abstractmethod
    def outputs(self, job_id: str) -> list[OutputFile]: ...
