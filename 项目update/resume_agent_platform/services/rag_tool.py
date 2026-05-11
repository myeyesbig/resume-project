from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Sequence

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from resume_rag.core.service import get_rag_service


class RagToolService:
    def __init__(self) -> None:
        self.rag = get_rag_service()

    def knowledge_search(self, query: str, session_id: str) -> dict[str, Any]:
        return self.rag.answer(query=query, session_id=f"agent-{session_id}")

    def ingest_uploads(self, files: Sequence[Any]) -> dict[str, Any]:
        return self.rag.ingest(files)

    def delete_file(self, file_id: str) -> dict[str, Any]:
        return self.rag.delete_file(file_id)

    def knowledge_summary(self) -> dict[str, Any]:
        return self.rag.get_summary()
