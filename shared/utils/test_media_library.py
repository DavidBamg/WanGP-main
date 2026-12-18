import json
from pathlib import Path

from shared.utils.gallery_sources import GALLERY_SOURCES, VIDEO
from shared.utils.media_library import MediaLibraryStore, TRASH_RETENTION_DAYS
from shared.utils.workspaces import WorkspaceStore
from plugins.library.plugin import MediaLibraryPlugin


def _workspace_store(root, media_by_name):
    workspaces = WorkspaceStore(root)
    workspace_id = workspaces.catalog()[0]["id"]
    gallery = {"current_gallery_source": VIDEO.id, "selected_video_time": None}
    for source in GALLERY_SOURCES:
        paths = media_by_name.get(source.id, [])
        gallery[source.files_key] = paths
        gallery[source.settings_key] = [{} for _ in paths]
        gallery[source.selected_key] = len(paths) - 1
        gallery[source.last_selected_key] = True
    workspaces.save(workspace_id, gallery)
    return workspaces


def _write_video(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"video")
    path.with_suffix(".json").write_text('{"prompt":"test"}', encoding="utf-8")
    sidecar = path.with_name(path.stem + "_captions.vtt")
    sidecar.write_text("captions", encoding="utf-8")
    path.with_name(path.name + ".wangp-files.json").write_text(
        json.dumps(["_captions.vtt"]), encoding="utf-8"
    )
    return path


def test_library_indexes_media_across_workspaces_and_deduplicates_paths(tmp_path):
    media = _write_video(tmp_path / "outputs" / "clip.mp4")
    audio = tmp_path / "outputs" / "sound.wav"
    audio.write_bytes(b"audio")
    workspaces = _workspace_store(tmp_path / "workspaces", {"video": [str(media)]})
    second_id = workspaces.create("Second")
    second = {"current_gallery_source": VIDEO.id, "selected_video_time": None}
    for source in GALLERY_SOURCES:
        paths = [str(media)] if source is VIDEO else ([str(audio)] if source.id == "audio" else [])
        second[source.files_key] = paths
        second[source.settings_key] = [{} for _ in paths]
        second[source.selected_key] = len(paths) - 1
        second[source.last_selected_key] = True
    workspaces.save(second_id, second)

    items = MediaLibraryStore(tmp_path / "library").media_items(workspaces)

    assert {item["name"] for item in items} == {"clip.mp4", "sound.wav"}
    clip = next(item for item in items if item["name"] == "clip.mp4")
    assert len(clip["workspaces"]) == 2


def test_favorites_sort_first_and_can_be_removed(tmp_path):
    older = tmp_path / "outputs" / "older.png"
    newer = tmp_path / "outputs" / "newer.png"
    older.parent.mkdir(parents=True)
    older.write_bytes(b"older")
    newer.write_bytes(b"newer")
    workspaces = _workspace_store(tmp_path / "workspaces", {"video": [str(older), str(newer)]})
    store = MediaLibraryStore(tmp_path / "library")
    items = store.media_items(workspaces)
    older_item = next(item for item in items if item["name"] == "older.png")

    store.set_favorite(workspaces, older_item["id"], True)

    assert store.media_items(workspaces)[0]["id"] == older_item["id"]
    assert store.media_items(workspaces)[0]["favorite"] is True
    store.set_favorite(workspaces, older_item["id"], False)
    assert store.media_items(workspaces)[0]["name"] == "newer.png"


def test_library_indexes_saved_generation_settings(tmp_path):
    media = tmp_path / "outputs" / "clip.mp4"
    media.parent.mkdir(parents=True)
    media.write_bytes(b"video")
    workspaces = _workspace_store(tmp_path / "workspaces", {"video": [str(media)]})
    workspace_id = workspaces.catalog()[0]["id"]
    record = workspaces.get(workspace_id)
    record["gallery"][VIDEO.settings_key][0] = {"model_type": "test-model", "prompt": "test prompt"}
    workspaces.save(workspace_id, record["gallery"])

    item = MediaLibraryStore(tmp_path / "library").media_items(workspaces)[0]

    assert item["settings"] == {"model_type": "test-model", "prompt": "test prompt"}


def test_library_uses_gallery_kind_for_wangp_world_outputs(tmp_path):
    world = tmp_path / "outputs" / "world-output"
    world.parent.mkdir(parents=True)
    world.write_bytes(b"world")
    workspaces = _workspace_store(tmp_path / "workspaces", {"world": [str(world)]})

    item = MediaLibraryStore(tmp_path / "library").media_items(workspaces)[0]

    assert item["kind"] == "world"


def test_trash_and_restore_moves_media_bundle_including_companion_ledger(tmp_path):
    media = _write_video(tmp_path / "outputs" / "clip.mp4")
    workspaces = _workspace_store(tmp_path / "workspaces", {"video": [str(media)]})
    store = MediaLibraryStore(tmp_path / "library")
    item = store.media_items(workspaces)[0]

    trashed = store.trash_media(workspaces, [item["id"]])[0]

    assert not media.exists()
    assert not media.with_suffix(".json").exists()
    assert not media.with_name(media.stem + "_captions.vtt").exists()
    assert not media.with_name(media.name + ".wangp-files.json").exists()
    assert store.trash_items()[0]["id"] == trashed["id"]

    store.restore(trashed["id"])

    assert media.read_bytes() == b"video"
    assert media.with_suffix(".json").is_file()
    assert media.with_name(media.stem + "_captions.vtt").is_file()
    assert media.with_name(media.name + ".wangp-files.json").is_file()
    assert store.trash_items() == []


def test_collection_delete_trashes_only_collection_copies(tmp_path):
    media = _write_video(tmp_path / "outputs" / "clip.mp4")
    workspaces = _workspace_store(tmp_path / "workspaces", {"video": [str(media)]})
    store = MediaLibraryStore(tmp_path / "library")
    item = store.media_items(workspaces)[0]

    collection = store.create_collection(workspaces, "Favorites", [item["id"]], color="#12aBcD")
    copied = collection["items"][0]["path"]
    assert collection["color"] == "#12abcd"
    assert store.collections()[0]["color"] == "#12abcd"
    assert copied != str(media)
    assert media.is_file()
    assert copied and Path(copied).is_file()

    trashed = store.trash_collection(collection["id"])

    assert media.is_file()
    assert store.collections() == []
    assert store.trash_items()[0]["id"] == trashed["id"]
    restored = store.restore(trashed["id"])

    assert restored == {"kind": "collection", "name": "Favorites"}
    assert store.collection(collection["id"])["items"][0]["path"] == copied
    assert media.is_file()


def test_legacy_collection_without_color_gets_default_color(tmp_path):
    media = _write_video(tmp_path / "outputs" / "clip.mp4")
    workspaces = _workspace_store(tmp_path / "workspaces", {"video": [str(media)]})
    store = MediaLibraryStore(tmp_path / "library")
    item = store.media_items(workspaces)[0]
    collection = store.create_collection(workspaces, "Legacy", [item["id"]])
    manifest = store._collection_dir(collection["id"]) / "collection.json"
    record = store._read_json(manifest)
    record.pop("color")
    store._write_json(manifest, record)

    assert MediaLibraryStore(tmp_path / "library").collection(collection["id"])["color"] == "#ff8a24"


def test_trash_purges_at_fifteen_day_boundary(tmp_path):
    media = _write_video(tmp_path / "outputs" / "clip.mp4")
    workspaces = _workspace_store(tmp_path / "workspaces", {"video": [str(media)]})
    store = MediaLibraryStore(tmp_path / "library")
    item = store.media_items(workspaces)[0]
    trashed = store.trash_media(workspaces, [item["id"]])[0]
    record_path = store._trash_dir(trashed["id"]) / "record.json"
    record = store._read_json(record_path)
    record["deleted_at"] = 100
    store._write_json(record_path, record)

    assert store.purge_expired(now=100 + TRASH_RETENTION_DAYS * 86400 - 1) == []
    assert store.purge_expired(now=100 + TRASH_RETENTION_DAYS * 86400) == [trashed["id"]]
    assert store.trash_items() == []


def test_selection_parser_accepts_sidebar_ids_envelope():
    assert MediaLibraryPlugin._parse_ids(
        json.dumps({"ids": ["media-one", "media-one", "media-two"], "nonce": 1})
    ) == ["media-one", "media-two"]
