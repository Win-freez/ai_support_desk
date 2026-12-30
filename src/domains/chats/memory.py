import json
from dataclasses import dataclass
from typing import Self

from src.domains.chats.exceptions import ExceptionMemoryInvalid
from src.repositories.memory_chat.base.dtos import DTOFact, DTOMemory
from src.repositories.messages_chat.base.dtos import DTOMessage


@dataclass(frozen=True, slots=True)
class MemoryConversation:
    snapshot: DTOMemory

    def render(self) -> str:
        memory = self.snapshot
        if not memory.summary and not memory.facts:
            return ""
        return json.dumps(
            {
                "summary": memory.summary,
                "facts": [
                    {
                        "key": f.key,
                        "value": f.value,
                        "seq_source": f.seq_source,
                        "datetime_source": f.datetime_source.isoformat(),
                    }
                    for f in memory.facts
                ],
            },
            ensure_ascii=False,
        )

    def apply_summary(self, content: str, batch: list[DTOMessage]) -> Self:
        """Accept only a complete snapshot with traceable sources."""
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            raise ExceptionMemoryInvalid("Expected a JSON object") from None
        if not isinstance(data, dict):
            raise ExceptionMemoryInvalid("Expected a memory object")
        summary, raw = data.get("summary"), data.get("facts")
        if not isinstance(summary, str) or not summary.strip() or len(summary) > 4000:
            raise ExceptionMemoryInvalid("Invalid summary")
        if not isinstance(raw, list) or len(raw) > 24:
            raise ExceptionMemoryInvalid("Invalid fact list")
        prior = {f.key: f for f in self.snapshot.facts}
        dates = {m.seq: m.datetime_created for m in batch if m.role == "user"}
        facts: dict[str, DTOFact] = {}
        for item in raw:
            if not isinstance(item, dict):
                raise ExceptionMemoryInvalid("Invalid fact")
            key, value, seq = item.get("key"), item.get("value"), item.get("seq_source")
            if (
                not isinstance(key, str)
                or not key.strip()
                or len(key) > 64
                or key in facts
                or not isinstance(value, str)
                or not value.strip()
                or len(value) > 256
                or type(seq) is not int
            ):
                raise ExceptionMemoryInvalid("Invalid fact fields")
            if seq in dates:
                facts[key] = DTOFact(key, value, seq, dates[seq])
            elif key in prior and (prior[key].seq_source, prior[key].value) == (
                seq,
                value,
            ):
                facts[key] = prior[key]
            else:
                raise ExceptionMemoryInvalid("Unknown fact source")
        return type(self)(
            DTOMemory(
                summary.strip(),
                tuple(facts.values()),
                batch[-1].seq,
                self.snapshot.version + 1,
            )
        )
