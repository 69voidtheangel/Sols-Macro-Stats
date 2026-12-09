from __future__ import annotations

import re
from typing import Any


def extract_embed_text(embeds: list[Any]) -> str:
    """Collect visible text from every embed, deliberately excluding message content."""
    parts: list[str] = []
    for embed in embeds:
        if embed.title:
            parts.append(str(embed.title))
        if embed.description:
            parts.append(str(embed.description))
        if embed.author and embed.author.name:
            parts.append(str(embed.author.name))
        if embed.footer and embed.footer.text:
            parts.append(str(embed.footer.text))
        for field in embed.fields:
            if field.name:
                parts.append(str(field.name))
            if field.value:
                parts.append(str(field.value))
    return "\n".join(parts)


def is_ignored_embed_text(text: str) -> bool:
    """Ignore an embed if it contains 'ended' anywhere, regardless of case."""
    return bool(text and "ended" in text.casefold())


def find_biomes(text: str, biomes: list[dict[str, Any]]) -> dict[str, str]:
    """Return one match per biome, unless the embed contains 'ended'."""
    found: dict[str, str] = {}
    if not text or is_ignored_embed_text(text):
        return found

    candidates: list[tuple[int, str, str]] = []
    for biome in biomes:
        for alias in [biome["name"], *biome.get("aliases", [])]:
            alias = str(alias).strip()
            if alias:
                candidates.append((len(alias), biome["key"], alias))

    # Prefer longer aliases first (e.g. "The Radiant Forest" before "Forest").
    candidates.sort(reverse=True)
    ambiguous_names = {"normal", "hell", "null"}
    for _, key, alias in candidates:
        if key in found:
            continue
        escaped_parts = [re.escape(part) for part in re.split(r"\s+", alias.strip())]
        flexible_alias = r"\s+".join(escaped_parts)
        pattern = re.compile(rf"(?<!\w){flexible_alias}(?!\w)", re.IGNORECASE)
        match = pattern.search(text)
        if not match:
            continue

        # These three are common ordinary English words. Require nearby biome
        # context (or an embed consisting solely of the biome name) to reduce
        # accidental counts such as "what the hell happened?" or "returned null".
        if alias.casefold() in ambiguous_names:
            context_start = max(0, match.start() - 32)
            context_end = min(len(text), match.end() + 32)
            context = text[context_start:context_end]
            has_biome_context = re.search(
                r"\b(biome|spawned|spawn|appeared|entered|detected|encountered)\b",
                context,
                re.IGNORECASE,
            )
            if text.strip().casefold() != alias.casefold() and not has_biome_context:
                continue

        found[key] = match.group(0)
    return found
