"""Saved-media collections and a recoverable, time-limited trash."""
import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from shared.utils.gallery_sources import GALLERY_SOURCES
from shared.utils.utils import get_media_kind
from shared.utils.workspace_storage import bundle_files, copy_bundle

TRASH_RETENTION_DAYS = 15
DEFAULT_COLLECTION_COLOR = "#ff8a24"
_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class MediaLibraryStore:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.collections_root = self.root / "collections"
        self.trash_root = self.root / "trash"
        self.favorites_path = self.root / "favorites.json"
        self.lock = threading.RLock()

    @staticmethod
    def _write_json(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8") as stream:
                json.dump(value, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise

    @staticmethod
    def _read_json(path):
        try:
            with path.open("r", encoding="utf-8") as stream:
                record = json.load(stream)
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise ValueError(f"Could not read media-library record {path.name}: {error}") from error
        if not isinstance(record, dict):
            raise ValueError(f"Invalid media-library record: {path.name}")
        return record

    @staticmethod
    def _validate_id(value):
        if not isinstance(value, str) or not _ID_RE.fullmatch(value):
            raise ValueError("Invalid media-library item.")
        return value

    def _collection_dir(self, collection_id):
        return self.collections_root / self._validate_id(collection_id)

    def _trash_dir(self, item_id):
        return self.trash_root / self._validate_id(item_id)

    @staticmethod
    def _media_id(path):
        normalized = os.path.normcase(os.path.abspath(path))
        return hashlib.sha256(os.fsencode(normalized)).hexdigest()[:32]

    def media_items(self, workspaces):
        favorites = self._favorites()
        items = {}
        for workspace in workspaces.catalog():
            record = workspaces.get(workspace["id"])
            for source in GALLERY_SOURCES:
                paths = record["gallery"].get(source.files_key, [])
                settings = record["gallery"].get(source.settings_key, [])
                for index, media_path in enumerate(paths):
                    if not isinstance(media_path, str) or not os.path.isfile(media_path):
                        continue
                    key = os.path.normcase(os.path.abspath(media_path))
                    item = items.get(key)
                    if item is None:
                        path = Path(media_path)
                        media_id = self._media_id(media_path)
                        item = {
                            "id": media_id,
                            "path": media_path,
                            "name": path.name,
                            "kind": get_media_kind(media_path) or source.kinds[-1],
                            "workspaces": [],
                            "modified": path.stat().st_mtime,
                            "favorite": media_id in favorites,
                            "settings": None,
                        }
                        items[key] = item
                    if item["settings"] is None and isinstance(settings, list) and index < len(settings) and isinstance(settings[index], dict):
                        item["settings"] = settings[index]
                    if workspace["name"] not in item["workspaces"]:
                        item["workspaces"].append(workspace["name"])
        return sorted(items.values(), key=lambda item: (not item["favorite"], -item["modified"], item["name"].casefold()))

    def _favorites(self):
        if not self.favorites_path.exists():
            return set()
        record = self._read_json(self.favorites_path)
        values = record.get("items")
        if not isinstance(values, list) or any(not isinstance(item, str) or not _ID_RE.fullmatch(item) for item in values):
            raise ValueError("Invalid media-library favorites record.")
        return set(values)

    def set_favorite(self, workspaces, media_id, favorite):
        media_id = self._validate_id(media_id)
        if not isinstance(favorite, bool):
            raise ValueError("Favorite state must be true or false.")
        with self.lock:
            if media_id not in {item["id"] for item in self.media_items(workspaces)}:
                raise ValueError("The selected media changed. Refresh the Library and try again.")
            favorites = self._favorites()
            if favorite:
                favorites.add(media_id)
            else:
                favorites.discard(media_id)
            self._write_json(self.favorites_path, {"items": sorted(favorites)})
        return favorite

    def _selected_media(self, workspaces, media_ids):
        if not isinstance(media_ids, (list, tuple)) or not media_ids:
            raise ValueError("Select at least one media item.")
        available = {item["id"]: item for item in self.media_items(workspaces)}
        selected = []
        seen = set()
        for media_id in media_ids:
            if not isinstance(media_id, str) or media_id not in available:
                raise ValueError("The selected media changed. Refresh the Library and try again.")
            if media_id not in seen:
                selected.append(available[media_id])
                seen.add(media_id)
        return selected

    @staticmethod
    def _collection_name(name):
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            raise ValueError("Enter a collection name between 1 and 100 characters.")
        return name.strip()

    def _read_collection(self, collection_id):
        directory = self._collection_dir(collection_id)
        manifest_path = directory / "collection.json"
        record = self._read_json(manifest_path)
        if record.get("id") != collection_id or not isinstance(record.get("name"), str) or not isinstance(record.get("items"), list):
            raise ValueError(f"Invalid collection record: {collection_id}")
        return {**record, "color": self._collection_color(record.get("color", DEFAULT_COLLECTION_COLOR))}

    @staticmethod
    def _collection_color(color):
        if not isinstance(color, str) or not _COLOR_RE.fullmatch(color):
            raise ValueError("Choose a valid collection color.")
        return color.lower()

    def collections(self):
        with self.lock:
            if not self.collections_root.is_dir():
                return []
            records = []
            for directory in self.collections_root.iterdir():
                if not directory.is_dir() or directory.is_symlink() or not _ID_RE.fullmatch(directory.name):
                    continue
                record = self._read_collection(directory.name)
                records.append({
                    "id": record["id"],
                    "name": record["name"],
                    "color": record["color"],
                    "count": len(record["items"]),
                    "created_at": record["created_at"],
                })
            return sorted(records, key=lambda record: (record["name"].casefold(), record["created_at"]))

    def collection(self, collection_id):
        with self.lock:
            record = self._read_collection(collection_id)
            directory = self._collection_dir(collection_id)
            result = dict(record)
            result["items"] = [
                {**item, "path": str((directory / item["path"]).resolve())}
                for item in record["items"]
            ]
            for item in result["items"]:
                if not Path(item["path"]).is_relative_to((directory / "media").resolve()):
                    raise ValueError("A collection media path escapes its collection.")
            return result

    def _copy_into_collection(self, directory, record, media_items):
        known_ids = {item.get("source_id") for item in record["items"]}
        original_count = len(record["items"])
        created = []
        try:
            for media in media_items:
                if media["id"] in known_ids:
                    continue
                destination, files = copy_bundle(media["path"], directory / "media")
                created.extend(files)
                relative = Path(destination).resolve().relative_to(directory.resolve()).as_posix()
                record["items"].append({
                    "id": uuid.uuid4().hex,
                    "name": Path(destination).name,
                    "path": relative,
                    "kind": media["kind"],
                    "source_id": media["id"],
                    "original_path": media["path"],
                })
                known_ids.add(media["id"])
            return created
        except BaseException:
            for path in reversed(created):
                path.unlink(missing_ok=True)
            del record["items"][original_count:]
            raise

    def create_collection(self, workspaces, name, media_ids, color=DEFAULT_COLLECTION_COLOR):
        name = self._collection_name(name)
        color = self._collection_color(color)
        with self.lock:
            media_items = self._selected_media(workspaces, media_ids)
            collection_id = uuid.uuid4().hex
            directory = self._collection_dir(collection_id)
            directory.mkdir(parents=True, exist_ok=False)
            record = {"id": collection_id, "name": name, "color": color, "created_at": time.time(), "items": []}
            try:
                self._copy_into_collection(directory, record, media_items)
                self._write_json(directory / "collection.json", record)
            except BaseException:
                shutil.rmtree(directory)
                raise
            return self.collection(collection_id)

    def add_to_collection(self, workspaces, collection_id, media_ids):
        with self.lock:
            media_items = self._selected_media(workspaces, media_ids)
            directory = self._collection_dir(collection_id)
            record = self._read_collection(collection_id)
            old_items = list(record["items"])
            try:
                self._copy_into_collection(directory, record, media_items)
                if record["items"] == old_items:
                    raise ValueError("The selected media is already in this collection.")
                self._write_json(directory / "collection.json", record)
            except BaseException:
                added = record["items"][len(old_items):]
                for item in added:
                    bundle = directory / item["path"]
                    for path in bundle_files(bundle).values():
                        path.unlink(missing_ok=True)
                    bundle.with_name(bundle.name + ".wangp-files.json").unlink(missing_ok=True)
                record["items"] = old_items
                raise
            return self.collection(collection_id)

    @staticmethod
    def _media_bundle(path):
        source = Path(path)
        if source.is_symlink():
            raise ValueError("Media stored through a symbolic link cannot be moved to Trash.")
        source = source.resolve()
        bundle = list(bundle_files(source).values())
        ledger = source.with_name(source.name + ".wangp-files.json")
        if ledger.is_file():
            bundle.append(ledger)
        return list(dict.fromkeys(Path(item).resolve() for item in bundle))

    def _trash_media_path(self, path, *, name=None, kind=None, collection_name=None):
        source = Path(path)
        if source.is_symlink():
            raise ValueError("Media stored through a symbolic link cannot be moved to Trash.")
        source = source.resolve()
        files = self._media_bundle(source)
        item_id = uuid.uuid4().hex
        directory = self._trash_dir(item_id)
        payload = directory / "payload"
        payload.mkdir(parents=True, exist_ok=False)
        entries = [
            {"original_path": str(file), "trash_path": f"payload/{index:03d}-{file.name}"}
            for index, file in enumerate(files)
        ]
        record = {
            "id": item_id,
            "kind": "media",
            "name": name or source.name,
            "media_kind": kind or get_media_kind(str(source)),
            "collection_name": collection_name,
            "deleted_at": time.time(),
            "files": entries,
        }
        self._write_json(directory / "record.json", record)
        moved = []
        try:
            for file, entry in zip(files, entries):
                destination = directory / entry["trash_path"]
                shutil.move(str(file), str(destination))
                moved.append((destination, file))
        except BaseException:
            for destination, original in reversed(moved):
                original.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(destination), str(original))
            shutil.rmtree(directory)
            raise
        return record

    def trash_media(self, workspaces, media_ids):
        with self.lock:
            selected = self._selected_media(workspaces, media_ids)
            return [
                self._trash_media_path(item["path"], name=item["name"], kind=item["kind"])
                for item in selected
            ]

    def trash_collection(self, collection_id):
        with self.lock:
            record = self._read_collection(collection_id)
            source = self._collection_dir(collection_id)
            item_id = uuid.uuid4().hex
            destination = self._trash_dir(item_id)
            payload = destination / "collection"
            destination.mkdir(parents=True, exist_ok=False)
            trash_record = {
                "id": item_id,
                "kind": "collection",
                "name": record["name"],
                "count": len(record["items"]),
                "collection_id": collection_id,
                "deleted_at": time.time(),
                "payload": "collection",
            }
            try:
                shutil.move(str(source), str(payload))
                self._write_json(destination / "record.json", trash_record)
            except BaseException:
                if payload.exists():
                    shutil.move(str(payload), str(source))
                shutil.rmtree(destination)
                raise
            return trash_record

    def trash_items(self):
        with self.lock:
            if not self.trash_root.is_dir():
                return []
            records = []
            for directory in self.trash_root.iterdir():
                if not directory.is_dir() or directory.is_symlink() or not _ID_RE.fullmatch(directory.name):
                    continue
                record = self._read_json(directory / "record.json")
                if record.get("id") != directory.name or record.get("kind") not in {"media", "collection"}:
                    raise ValueError(f"Invalid Trash entry: {directory.name}")
                if not isinstance(record.get("deleted_at"), (int, float)):
                    raise ValueError(f"Invalid Trash timestamp: {directory.name}")
                records.append(record)
            return sorted(records, key=lambda record: record["deleted_at"], reverse=True)

    def restore(self, item_id):
        with self.lock:
            directory = self._trash_dir(item_id)
            record = self._read_json(directory / "record.json")
            if record.get("id") != item_id:
                raise ValueError("Invalid Trash entry.")
            if record.get("kind") == "collection":
                collection_id = self._validate_id(record.get("collection_id"))
                destination = self._collection_dir(collection_id)
                if destination.exists():
                    raise FileExistsError("A collection with this ID already exists.")
                payload = directory / record.get("payload", "collection")
                if not payload.is_dir() or payload.is_symlink():
                    raise FileNotFoundError("The trashed collection files are unavailable.")
                shutil.move(str(payload), str(destination))
                shutil.rmtree(directory)
                return {"kind": "collection", "name": record["name"]}
            if record.get("kind") != "media" or not isinstance(record.get("files"), list):
                raise ValueError("Invalid Trash media entry.")
            targets = []
            for entry in record["files"]:
                original = Path(entry["original_path"])
                trashed = (directory / entry["trash_path"]).resolve()
                if not trashed.is_relative_to(directory.resolve()):
                    raise ValueError("A Trash path escapes its item.")
                if original.exists():
                    raise FileExistsError(f"Cannot restore because a file already exists: {original}")
                if not trashed.is_file():
                    raise FileNotFoundError(f"Trashed media is unavailable: {trashed.name}")
                targets.append((trashed, original))
            moved = []
            try:
                for trashed, original in targets:
                    original.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(trashed), str(original))
                    moved.append((original, trashed))
            except BaseException:
                for original, trashed in reversed(moved):
                    trashed.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(original), str(trashed))
                raise
            result = {"kind": "media", "name": record["name"]}
            shutil.rmtree(directory)
            return result

    def permanently_delete(self, item_id):
        with self.lock:
            directory = self._trash_dir(item_id)
            record = self._read_json(directory / "record.json")
            if record.get("id") != item_id:
                raise ValueError("Invalid Trash entry.")
            shutil.rmtree(directory)

    def purge_expired(self, *, now=None):
        now = time.time() if now is None else now
        cutoff = now - TRASH_RETENTION_DAYS * 86400
        with self.lock:
            expired = [record["id"] for record in self.trash_items() if record["deleted_at"] <= cutoff]
            for item_id in expired:
                shutil.rmtree(self._trash_dir(item_id))
            return expired
