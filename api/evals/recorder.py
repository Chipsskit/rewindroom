"""Saves a model's answers, so the eval can be repeated for free and without a key. The idea is from FaultNote.

The key of a recording is a hash of the full request. A changed prompt, tool or ledger no longer matches,
and that is on purpose: the change has to be measured again.
"""

import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from rewindroom.agent.llm import ChatModel, Message, Reply, ToolCall


class NotRecordedError(Exception):
    pass


class RecordedModel:
    """Answers from the file. With an inner model, it asks that one for whatever is missing."""

    def __init__(self, name: str, file: Path, inner: ChatModel | None = None) -> None:
        self.name = name
        self._file = file
        self._inner = inner
        lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
        self._known: dict[str, dict[str, Any]] = {e["key"]: e["reply"] for e in map(json.loads, lines)}

    async def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> Reply:
        request = json.dumps([self.name, messages, tools], sort_keys=True, ensure_ascii=False)
        key = hashlib.sha256(request.encode()).hexdigest()[:24]
        if key not in self._known:
            if self._inner is None:
                raise NotRecordedError("The prompt, the tools or the ledger changed since the recording.")
            self._known[key] = asdict(await self._inner.complete(messages, tools))
            self._file.parent.mkdir(parents=True, exist_ok=True)
            with self._file.open("a", encoding="utf-8") as file:
                file.write(json.dumps({"key": key, "reply": self._known[key]}, ensure_ascii=False) + "\n")
        saved = self._known[key]
        return Reply(**{**saved, "tool_calls": [ToolCall(**call) for call in saved["tool_calls"]]})
