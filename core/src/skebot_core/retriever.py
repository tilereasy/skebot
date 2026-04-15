"""Simple keyword-based snippet retriever for Lua library."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

@dataclass(frozen=True)
class Snippet:
    name: str
    category: str
    code: str
    desc: str
    tags: list[str]

class SnippetRetriever:
    def __init__(self, library_path: str | Path):
        self.library_path = Path(library_path)
        self._snippets: list[Snippet] = []
        self._load_library()

    def _load_library(self) -> None:
        if not self.library_path.exists():
            return

        for root, _, files in os.walk(self.library_path):
            category = Path(root).name
            for file in files:
                if file.endswith(".lua"):
                    path = Path(root) / file
                    self._snippets.append(self._parse_file(path, category))

    def _parse_file(self, path: Path, category: str) -> Snippet:
        content = path.read_text(encoding="utf-8")
        desc = ""
        tags = []
        
        desc_match = re.search(r"--\s*desc:\s*(.*)", content)
        if desc_match:
            desc = desc_match.group(1).strip()
            
        tags_match = re.search(r"--\s*tags:\s*(.*)", content)
        if tags_match:
            tags = [t.strip().lower() for t in tags_match.group(1).split(",") if t.strip()]

        return Snippet(
            name=path.stem,
            category=category,
            code=content,
            desc=desc,
            tags=tags
        )

    def retrieve(self, query: str, limit: int = 3) -> list[Snippet]:
        """Find best matching snippets for the query."""
        if not query:
            return []

        tokens = set(re.findall(r"[A-Za-zА-Яа-я0-9]+", query.lower()))
        if not tokens:
            return []

        scored: list[tuple[float, Snippet]] = []
        for s in self._snippets:
            score = 0.0
            # Match by name
            if s.name.lower() in tokens:
                score += 5.0
            
            # Match by tags
            for tag in s.tags:
                if tag in tokens:
                    score += 3.0
            
            # Match by description keywords
            desc_tokens = set(re.findall(r"[A-Za-zА-Яа-я0-9]+", s.desc.lower()))
            common_desc = tokens.intersection(desc_tokens)
            score += len(common_desc) * 1.5

            if score > 0:
                scored.append((score, s))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [s for _, s in scored[:limit]]

    def format_as_prompt_block(self, snippets: Iterable[Snippet]) -> str:
        if not snippets:
            return ""
        
        blocks = []
        for s in snippets:
            blocks.append(f"-- Snippet: {s.category}/{s.name}\n-- Description: {s.desc}\n{s.code}")
        
        return "\n\n".join(blocks)
