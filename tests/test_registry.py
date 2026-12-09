import json
from pathlib import Path


def test_bundled_registry_has_expected_category_counts():
    path = Path(__file__).resolve().parents[1] / "config" / "biomes.json"
    registry = json.loads(path.read_text(encoding="utf-8"))
    counts = {}
    for biome in registry["biomes"]:
        counts[biome["category"]] = counts.get(biome["category"], 0) + 1
    assert counts == {
        "Regular": 11,
        "Rare": 5,
        "Limited": 5,
        "Event": 2,
        "Collaboration": 5,
    }
    assert len({biome["name"] for biome in registry["biomes"]}) == 28
