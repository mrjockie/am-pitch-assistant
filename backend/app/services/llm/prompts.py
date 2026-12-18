"""Versioned prompt templates loaded from /prompts/*.md.

File format:

    ---
    name: tag_suggestion
    version: 1.0.0
    tier: fast            # fast | strong  -> which configured model to use
    description: ...
    ---
    ## system
    ...system prompt...
    ## user
    ...user message with {{variables}}...

The product team can tune prompts without touching code; the version is logged with every LLM call.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from app.config import get_settings

_VAR = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: str
    tier: str
    description: str
    system: str
    user: str

    def render(self, **variables: object) -> tuple[str, str]:
        def sub(text: str) -> str:
            def repl(m: re.Match) -> str:
                key = m.group(1)
                if key not in variables:
                    raise KeyError(f"Prompt '{self.name}' needs variable '{key}'")
                return str(variables[key])

            return _VAR.sub(repl, text)

        return sub(self.system), sub(self.user)


def parse_prompt(text: str) -> PromptTemplate:
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        raise ValueError("Prompt file must start with YAML front-matter")
    meta = yaml.safe_load(m.group(1)) or {}
    body = m.group(2)
    parts = re.split(r"^## (system|user)\s*$", body, flags=re.M)
    sections: dict[str, str] = {}
    for i in range(1, len(parts) - 1, 2):
        sections[parts[i]] = parts[i + 1].strip()
    if "system" not in sections or "user" not in sections:
        raise ValueError("Prompt file needs '## system' and '## user' sections")
    tier = meta.get("tier", "strong")
    if tier not in ("fast", "strong"):
        raise ValueError("tier must be 'fast' or 'strong'")
    return PromptTemplate(
        name=meta["name"],
        version=str(meta["version"]),
        tier=tier,
        description=meta.get("description", ""),
        system=sections["system"],
        user=sections["user"],
    )


@lru_cache(maxsize=64)
def _load(path: str, mtime: float) -> PromptTemplate:
    return parse_prompt(Path(path).read_text(encoding="utf-8"))


def load_prompt(name: str) -> PromptTemplate:
    path = Path(get_settings().prompts_dir) / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt template not found: {path}")
    return _load(str(path), path.stat().st_mtime)


def list_prompts() -> list[PromptTemplate]:
    d = Path(get_settings().prompts_dir)
    return [load_prompt(p.stem) for p in sorted(d.glob("*.md"))]
