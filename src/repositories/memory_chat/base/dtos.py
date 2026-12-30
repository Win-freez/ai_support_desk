from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class DTOFact:
    key: str
    value: str
    seq_source: int
    datetime_source: datetime


@dataclass(frozen=True, slots=True)
class DTOMemory:
    summary: str = ""
    facts: tuple[DTOFact, ...] = ()
    seq_summarized: int = 0
    version: int = 0
