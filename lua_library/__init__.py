"""Lua snippet library — search and retrieve code patterns."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class Snippet:
    name: str
    category: str
    path: str
    tags: list[str]
    desc: str
    code: str
    score: float = 0.0


SNIPPETS_DIR = Path(__file__).parent / "snippets"


class SnippetLibrary:
    def __init__(self, snippets_dir: Path | None = None):
        self.snippets_dir = snippets_dir or SNIPPETS_DIR
        self._cache: list[Snippet] | None = None

    def load_all(self) -> list[Snippet]:
        if self._cache is not None:
            return self._cache
        snippets = []
        if not self.snippets_dir.exists():
            return snippets
        for p in self.snippets_dir.rglob("*.lua"):
            code = p.read_text(encoding="utf-8")
            meta = self._parse_meta(code)
            snippets.append(Snippet(
                name=p.stem, category=p.parent.name,
                path=str(p), tags=meta["tags"],
                desc=meta["desc"], code=code,
            ))
        self._cache = snippets
        return snippets

    def search(self, query: str, top_k: int = 5) -> list[Snippet]:
        words = query.lower().split()
        hits = []
        for s in self.load_all():
            haystack = f"{s.name} {s.desc} {' '.join(s.tags)} {s.category}".lower()
            score = sum(1 for w in words if w in haystack)
            if score > 0:
                hits.append(Snippet(
                    name=s.name, category=s.category, path=s.path,
                    tags=s.tags, desc=s.desc, code=s.code, score=score,
                ))
        hits.sort(key=lambda x: x.score, reverse=True)
        return hits[:top_k]

    def get_categories(self) -> list[str]:
        return sorted({s.category for s in self.load_all()})

    def get_by_category(self, cat: str) -> list[Snippet]:
        return [s for s in self.load_all() if s.category == cat]

    def format_for_prompt(self, snippets: list[Snippet]) -> str:
        parts = []
        for s in snippets:
            parts.append(f"--- {s.category}/{s.name} ---\n-- {s.desc}\n{s.code}\n")
        return "\n".join(parts)

    def reload(self):
        self._cache = None
        self.load_all()

    @staticmethod
    def _parse_meta(code: str) -> dict:
        tags, desc = [], ""
        for line in code.splitlines():
            l = line.strip()
            if l.startswith("-- tags:"):
                tags = [t.strip() for t in l.replace("-- tags:", "").split(",") if t.strip()]
            elif l.startswith("-- desc:"):
                desc = l.replace("-- desc:", "").strip()
        return {"tags": tags, "desc": desc}
