import json

from database.db import Database


def make_db(tmp_path):
    registry = tmp_path / "biomes.json"
    registry.write_text(json.dumps({"biomes": [{"name": "Rainy", "category": "Regular", "aliases": []}]}), encoding="utf-8")
    db = Database(tmp_path / "test.sqlite3", registry)
    db.seed_guild(123)
    return db


def test_message_reprocessing_replaces_detection(tmp_path):
    db = make_db(tmp_path)
    db.record_webhook_message(123, 10, 20, 30, "Rainy", {"rainy": "Rainy"})
    db.record_webhook_message(123, 10, 20, 30, "No biome now", {})
    assert db.get_statistics(123) == []
    assert len(db.get_unknown_messages(123)) == 1
    db.close()


def test_same_biome_counted_once_per_message(tmp_path):
    db = make_db(tmp_path)
    db.record_webhook_message(123, 10, 20, 30, "Rainy Rainy", {"rainy": "Rainy"})
    db.record_webhook_message(123, 11, 21, 30, "Rainy", {"rainy": "Rainy"})
    assert db.get_statistics(123)[0]["detected_count"] == 2
    db.close()


def test_channel_checkpoint_is_saved_and_removed_with_channel(tmp_path):
    db = make_db(tmp_path)
    db.add_channel(123, 456, 789, 111)
    assert db.get_checkpoint(123, 456) == 111
    db.set_checkpoint(123, 456, 222)
    assert db.get_checkpoint(123, 456) == 222
    assert db.remove_channel(123, 456)
    assert db.get_checkpoint(123, 456) is None
    db.close()


def test_alias_addition_updates_registry(tmp_path):
    db = make_db(tmp_path)
    assert db.add_biome_aliases(123, "Rainy", ["Rainstorm", "RAINSTORM"])
    rainy = db.find_biome(123, "rainy")
    items = db.get_biomes(123)
    rainy_item = next(item for item in items if item["key"] == rainy["biome_key"])
    assert rainy_item["aliases"] == ["Rainstorm"]
    db.close()


def test_ended_message_clears_old_detection_and_is_not_unknown(tmp_path):
    db = make_db(tmp_path)
    db.record_webhook_message(123, 10, 20, 30, "Rainy biome", {"rainy": "Rainy"})
    db.record_webhook_message(123, 10, 20, 30, "Rainy biome has ENDED", {})
    assert db.get_statistics(123) == []
    assert db.get_unknown_messages(123) == []
    db.close()



def test_database_startup_removes_older_ended_detections(tmp_path):
    registry = tmp_path / "biomes.json"
    registry.write_text(
        json.dumps({"biomes": [{"name": "Rainy", "category": "Regular", "aliases": []}]}),
        encoding="utf-8",
    )
    db_path = tmp_path / "test.sqlite3"
    db = Database(db_path, registry)
    db.seed_guild(123)
    db.record_webhook_message(123, 10, 20, 30, "Rainy", {"rainy": "Rainy"})
    with db.connection:
        db.connection.execute(
            "UPDATE processed_messages SET embed_text=? WHERE guild_id=? AND message_id=?",
            ("Rainy biome ENDED", 123, 20),
        )
    db.close()

    # Reopening runs the one-time cleanup against detections from older versions.
    db = Database(db_path, registry)
    db.seed_guild(123)
    assert db.get_statistics(123) == []
    assert db.get_unknown_messages(123) == []
    db.close()


def test_seed_updates_bundled_category_without_replacing_aliases(tmp_path):
    registry = tmp_path / "biomes.json"
    registry.write_text(
        json.dumps({"biomes": [{"name": "Ado Song", "category": "Collaboration", "aliases": ["Japanese title"]}]}),
        encoding="utf-8",
    )
    db_path = tmp_path / "test.sqlite3"
    db = Database(db_path, registry)
    db.seed_guild(123)
    db.add_biome_aliases(123, "Ado Song", ["Custom macro wording"])
    with db.connection:
        db.connection.execute(
            "UPDATE biomes SET category='Event' WHERE guild_id=123 AND biome_key='ado_song'"
        )
    db.close()

    db = Database(db_path, registry)
    db.seed_guild(123)
    biome = db.find_biome(123, "Ado Song")
    assert biome["category"] == "Collaboration"
    entry = next(item for item in db.get_biomes(123) if item["key"] == "ado_song")
    assert "Japanese title" in entry["aliases"]
    assert "Custom macro wording" in entry["aliases"]
    db.close()
