import json
import threading
from pathlib import Path
from types import SimpleNamespace

from shared.utils.gallery_sources import GALLERY_SOURCES, VIDEO
from shared.utils.workspaces import WorkspaceStore
from plugins.library.plugin import MediaLibraryPlugin


def _media(kind):
    return {
        "id": "media-1",
        "name": f"output.{kind}",
        "kind": kind,
        "path": "/tmp/output",
        "workspaces": ["Default"],
        "favorite": False,
        "settings": {},
    }


def test_video_card_has_play_badge_and_media_kind():
    card = MediaLibraryPlugin._media_card(_media("video"))

    assert 'data-kind="video"' in card
    assert 'class="wangp-library-preview" data-kind="video"' in card
    assert 'class="wangp-library-play-badge"' in card
    assert 'class="wangp-library-type"' in card


def test_non_video_card_has_kind_icon_without_video_play_badge():
    card = MediaLibraryPlugin._media_card(_media("image"))

    assert 'data-kind="image"' in card
    assert 'class="wangp-library-type"' in card
    assert 'class="wangp-library-play-badge"' not in card


def test_empty_library_renders_centered_empty_state_without_heading(monkeypatch):
    class EmptyStore:
        def purge_expired(self):
            pass

        def media_items(self, workspaces):
            return []

        def collections(self):
            return []

    plugin = MediaLibraryPlugin()
    monkeypatch.setattr(plugin, "_store", lambda state: EmptyStore())
    monkeypatch.setattr(plugin, "_workspace_store", lambda state: object())

    empty_state = plugin._render_library({})

    assert 'class="wangp-library-empty-state"' in empty_state
    assert "Nothing to see, start creating or drop media" in empty_state
    assert "No saved media found" not in empty_state
    assert "<h1" not in empty_state


def test_installed_apps_are_not_rendered_as_library_media(monkeypatch):
    class MixedStore:
        def purge_expired(self):
            pass

        def media_items(self, workspaces):
            return [
                {**_media("image"), "modified": 2},
                {**_media("app"), "modified": 1},
            ]

        def collections(self):
            return []

    plugin = MediaLibraryPlugin()
    monkeypatch.setattr(plugin, "_store", lambda state: MixedStore())
    monkeypatch.setattr(plugin, "_workspace_store", lambda state: object())

    rendered = plugin._render_library({})

    assert 'data-kind="image"' in rendered
    assert 'data-kind="app"' not in rendered


def test_installed_apps_are_not_rendered_in_collection_details(monkeypatch):
    class MixedStore:
        def collection(self, collection_id):
            return {
                "id": "a" * 32,
                "name": "Saved set",
                "color": "#2468ac",
                "items": [
                    {"name": "sample.png", "kind": "image", "path": "/tmp/sample.png"},
                    {"name": "plugin.wgpapp", "kind": "app", "path": "/tmp/plugin.wgpapp"},
                ],
            }

    plugin = MediaLibraryPlugin()
    monkeypatch.setattr(plugin, "_store", lambda state: MixedStore())

    rendered = plugin._render_collection_detail("collection-1", {})

    assert "sample.png" in rendered
    assert "plugin.wgpapp" not in rendered
    assert "Move to Trash" not in rendered


def test_collections_render_with_persisted_color_and_count(monkeypatch):
    class CollectionStore:
        def purge_expired(self):
            pass

        def media_items(self, workspaces):
            return []

        def collections(self):
            return [{"id": "a" * 32, "name": "Warm set", "color": "#f0a020", "count": 3}]

    plugin = MediaLibraryPlugin()
    monkeypatch.setattr(plugin, "_store", lambda state: CollectionStore())
    monkeypatch.setattr(plugin, "_workspace_store", lambda state: object())

    rendered = plugin._render_library({})

    assert 'data-library-collection-open="' + "a" * 32 + '"' in rendered
    assert "Warm set" in rendered
    assert "3 items" in rendered
    assert "--collection-color:#f0a020" in rendered
    assert "data-library-collection-trash" not in rendered
    assert "Move to Trash" not in rendered


def test_selection_mode_renders_checkbox_toolbar_and_collection_dialogs(monkeypatch):
    class PickerStore:
        def purge_expired(self):
            pass

        def media_items(self, workspaces):
            return [{**_media("image"), "modified": 1}]

        def collections(self):
            return []

    plugin = MediaLibraryPlugin()
    monkeypatch.setattr(plugin, "_store", lambda state: PickerStore())
    monkeypatch.setattr(plugin, "_workspace_store", lambda state: object())

    rendered = plugin._render_library({}, picker=True)

    assert 'class="wangp-library-select"' in rendered
    assert 'data-library-selection-toolbar' in rendered
    assert 'data-library-create-form' in rendered
    assert 'data-library-add-form' in rendered
    assert 'data-library-selection-add-open disabled' in rendered


def test_collection_foreground_has_contrast_for_light_and_dark_colors():
    assert MediaLibraryPlugin._collection_foreground("#ffffff") == "#171717"
    assert MediaLibraryPlugin._collection_foreground("#000000") == "#ffffff"


def test_create_collection_action_uses_selected_ids_and_color(monkeypatch):
    class Store:
        def create_collection(self, workspaces, name, media_ids, color):
            assert workspaces == "workspaces"
            assert name == "Favorites"
            assert media_ids == ["media-1"]
            assert color == "#12abef"
            return {"name": name, "items": [{}]}

    plugin = MediaLibraryPlugin()
    monkeypatch.setattr(plugin, "_store", lambda state: Store())
    monkeypatch.setattr(plugin, "_workspace_store", lambda state: "workspaces")
    monkeypatch.setattr(plugin, "_render_library", lambda state, picker=False: "updated")

    result = plugin._handle_library_action(
        '{"action":"create_collection","name":"Favorites","color":"#12abef","ids":["media-1"]}',
        {},
    )

    assert result[0] == "updated"
    assert "Created **Favorites**" in result[1]


def test_create_collection_action_copies_media_and_returns_library_page(tmp_path, monkeypatch):
    workspaces = WorkspaceStore(tmp_path / "workspaces")
    workspace_id = workspaces.catalog()[0]["id"]
    media_path = tmp_path / "library" / "uploads" / "sample.png"
    media_path.parent.mkdir(parents=True)
    media_path.write_bytes(b"sample image")
    gallery = {"current_gallery_source": VIDEO.id, "selected_video_time": None}
    for source in GALLERY_SOURCES:
        paths = [str(media_path)] if source is VIDEO else []
        gallery[source.files_key] = paths
        gallery[source.settings_key] = [{} for _ in paths]
        gallery[source.selected_key] = len(paths) - 1
        gallery[source.last_selected_key] = True
    workspaces.save(workspace_id, gallery)

    plugin = MediaLibraryPlugin()
    plugin.library_root = tmp_path / "library"
    monkeypatch.setattr(plugin, "_workspace_store", lambda _state: workspaces)
    store = plugin._store({})
    media_id = store.media_items(workspaces)[0]["id"]
    result = plugin._handle_library_action(
        json.dumps({
            "action": "create_collection",
            "name": "Saved images",
            "color": "#12abef",
            "ids": [media_id],
        }),
        {},
    )

    collection = store.collection(store.collections()[0]["id"])
    copied_path = Path(collection["items"][0]["path"])
    assert "Created **Saved images**" in result[1]
    assert "Saved images" in result[0]
    assert copied_path.is_file()
    assert media_path.is_file()


def test_library_store_uses_install_root_and_migrates_metadata(tmp_path, monkeypatch):
    workspaces = WorkspaceStore(tmp_path / "workspaces")
    legacy_root = workspaces.root / ".media_library"
    collection_id = "a" * 32
    collection_dir = legacy_root / "collections" / collection_id
    collection_dir.mkdir(parents=True)
    (collection_dir / "collection.json").write_text(json.dumps({
        "id": collection_id,
        "name": "Legacy collection",
        "color": "#2468ac",
        "created_at": 1,
        "items": [],
    }), encoding="utf-8")
    (legacy_root / "favorites.json").write_text('{"items":[]}', encoding="utf-8")
    (legacy_root / "uploads").mkdir()
    (legacy_root / "uploads" / "old.png").write_bytes(b"old media")

    plugin = MediaLibraryPlugin()
    plugin.library_root = tmp_path / "library"
    monkeypatch.setattr(plugin, "_workspace_store", lambda _state: workspaces)

    store = plugin._store({})
    assert store.root == (tmp_path / "library").resolve()
    assert all((store.root / folder).is_dir() for folder in ("uploads", "collections", "trash"))
    assert [item["name"] for item in store.collections()] == ["Legacy collection"]
    assert store.favorites_path.is_file()
    assert not (store.root / "uploads" / "old.png").exists()


def test_generation_outputs_with_shared_id_render_as_one_batch():
    first = {**_media("video"), "id": "first", "modified": 2, "settings": {"generation_id": "run-1"}}
    second = {**_media("video"), "id": "second", "modified": 3, "settings": {"generation_id": "run-1"}}

    grouped = MediaLibraryPlugin._group_batches([first, second])

    assert len(grouped) == 1
    assert grouped[0]["kind"] == "batch"
    assert [item["id"] for item in grouped[0]["items"]] == ["first", "second"]
    card = MediaLibraryPlugin._media_card(grouped[0])
    assert 'data-library-batch="' + grouped[0]["batch_id"] + '"' in card


def test_upload_is_persisted_and_reloadable_when_temp_file_has_no_extension(tmp_path, monkeypatch):
    workspaces = WorkspaceStore(tmp_path / "workspaces")
    workspace_id = workspaces.catalog()[0]["id"]
    generation = workspaces.get(workspace_id)["gallery"]
    generation.update({"current_gallery_source": "video", "selected_video_time": None})
    for source in GALLERY_SOURCES:
        generation.setdefault(source.files_key, [])
        generation.setdefault(source.selected_key, -1)
        generation.setdefault(source.last_selected_key, True)
    generation["runtime_lock"] = threading.Lock()
    host = SimpleNamespace(workspaces=workspaces, workspace_id=workspace_id)
    plugin = MediaLibraryPlugin()
    plugin.library_root = tmp_path / "library"
    plugin.get_gen_info = lambda state: state["gen"]
    monkeypatch.setattr("plugins.library.plugin.host_for_gen", lambda _gen: host)
    monkeypatch.setattr("shared.utils.media_settings.read_media_settings", lambda *_args: None)
    uploaded = tmp_path / "browser-upload" / "upload"
    uploaded.parent.mkdir()
    uploaded.write_bytes(b"test image")

    message, rendered = plugin._import_media(
        [SimpleNamespace(path=str(uploaded), orig_name="sample.png")],
        {"gen": generation},
    )

    persisted = workspaces.get(workspace_id)["gallery"][VIDEO.files_key][0]
    assert Path(persisted).is_file()
    assert Path(persisted).parent.name == "uploads"
    assert Path(persisted).parent.parent == (tmp_path / "library").resolve()
    assert "Added 1 file" in message
    reloaded = MediaLibraryPlugin()
    reloaded.get_gen_info = plugin.get_gen_info
    monkeypatch.setattr(reloaded, "_workspace_store", lambda _state: workspaces)
    items = MediaLibraryPlugin._store(reloaded, {"gen": generation}).media_items(workspaces)
    assert [item["name"] for item in items] == ["sample.png"]
    assert "sample.png" in rendered["value"]


def test_resolution_and_avatar_filter_metadata():
    assert MediaLibraryPlugin._resolution_tags({"resolution": "832x480"}) == {"480p"}
    assert MediaLibraryPlugin._resolution_tags({"resolution": "4096x2160"}) == {"4.2MP"}
    assert MediaLibraryPlugin._is_avatar({"model_type": "longcat_avatar"}) is True
