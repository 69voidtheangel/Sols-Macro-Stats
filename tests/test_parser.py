from core.parser import find_biomes, is_ignored_embed_text

BIOMES = [
    {"key": "cyberspace", "name": "Cyberspace", "aliases": []},
    {"key": "radiant_forest", "name": "The Radiant Forest", "aliases": ["Radiant Forest"]},
    {"key": "usseewa", "name": "うっせぇわ (Usseewa)", "aliases": ["Usseewa"]},
]


def test_case_insensitive_and_once_per_biome():
    matches = find_biomes("CYBERSPACE and cyberspace", BIOMES)
    assert matches == {"cyberspace": "CYBERSPACE"}


def test_phrase_alias_matches_with_flexible_whitespace():
    matches = find_biomes("A wild THE RADIANT   FOREST appeared", BIOMES)
    assert "radiant_forest" in matches


def test_does_not_match_inside_a_larger_word():
    assert find_biomes("My cyberSpacers are here", BIOMES) == {}


def test_unicode_canonical_name_and_english_alias_match():
    assert "usseewa" in find_biomes("Biome: うっせぇわ (Usseewa)", BIOMES)
    assert "usseewa" in find_biomes("Biome: USSEEWA appeared", BIOMES)


def test_common_word_biomes_need_biome_context():
    ambig = [
        {"key": "hell", "name": "Hell", "aliases": []},
        {"key": "normal", "name": "Normal", "aliases": []},
        {"key": "null", "name": "Null", "aliases": []},
    ]
    assert find_biomes("What the hell happened?", ambig) == {}
    assert find_biomes("Returned null after timeout", ambig) == {}
    assert find_biomes("HELL biome has appeared", ambig) == {"hell": "HELL"}


def test_ended_word_blocks_all_biome_matches_case_insensitively():
    assert is_ignored_embed_text("Biome ended: CYBERSPACE")
    assert is_ignored_embed_text("The event has ENDED; Dreamspace was active")
    assert find_biomes("CYBERSPACE\nBiome ENDED", BIOMES) == {}


def test_ended_filter_does_not_match_when_status_is_not_ended():
    assert not is_ignored_embed_text("The biome is currently active")
