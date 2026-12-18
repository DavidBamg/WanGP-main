import html
import hashlib
import json
import math
import os
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import gradio as gr

from shared.gradio.app_icons import icon
from shared.utils.gallery_sources import source_for_path
from shared.utils.media_library import MediaLibraryStore, TRASH_RETENTION_DAYS
from shared.utils.media_imports import persist_gallery_import
from shared.utils.plugins import WAN2GPPlugin
from shared.utils.utils import get_media_kind
from shared.utils.workspaces import capture_gallery
from shared.utils.workspace_storage import host_for_gen


class MediaLibraryPlugin(WAN2GPPlugin):
    def __init__(self):
        super().__init__()
        self.name = "Library"
        self.version = "1.0.0"
        self.description = "Browse saved media, create collections, and recover recently deleted items."
        self._stores = {}
        self.library_root = Path(__file__).resolve().parents[2] / "library"
        self._store_lock = threading.RLock()

    def setup_ui(self):
        self.request_component("state")
        self.request_global("get_gen_info")
        self.add_tab("library", "Library", self.create_library_ui, icon=icon("library"))
        self.add_tab("library_trash", "Trash", self.create_trash_ui, icon=icon("trash"))

    def _workspace_store(self, state):
        gen = self.get_gen_info(state)
        host = host_for_gen(gen)
        if host is None or host.workspaces is None:
            raise RuntimeError("The saved-media Library needs the active WanGP workspace store.")
        return host.workspaces

    def _store(self, state):
        workspace_root = self._workspace_store(state).root
        root = self.library_root
        key = str(root)
        with self._store_lock:
            root.mkdir(parents=True, exist_ok=True)
            legacy_root = workspace_root / ".media_library"
            for name in ("collections", "trash", "favorites.json"):
                source, destination = legacy_root / name, root / name
                if destination.exists() or not source.exists():
                    continue
                if source.is_dir():
                    shutil.copytree(source, destination)
                else:
                    shutil.copy2(source, destination)
            for name in ("uploads", "collections", "trash"):
                (root / name).mkdir(parents=True, exist_ok=True)
            if key not in self._stores:
                self._stores[key] = MediaLibraryStore(root)
            return self._stores[key]

    @staticmethod
    def _batch_id(generation_id):
        digest = hashlib.sha256(str(generation_id).encode("utf-8")).hexdigest()[:32]
        return "batch-" + digest

    @classmethod
    def _group_batches(cls, media):
        groups = {}
        for item in media:
            settings = item.get("settings")
            generation_id = settings.get("generation_id") if isinstance(settings, dict) else None
            if isinstance(generation_id, str) and generation_id:
                groups.setdefault(generation_id, []).append(item)
        grouped_ids = {item["id"] for members in groups.values() if len(members) > 1 for item in members}
        result = [item for item in media if item["id"] not in grouped_ids]
        for generation_id, members in groups.items():
            if len(members) < 2:
                continue
            first = members[0]
            result.append({
                "id": cls._batch_id(generation_id),
                "batch_id": cls._batch_id(generation_id),
                "name": f"Generation batch · {len(members)} items",
                "kind": "batch",
                "kinds": sorted(
                    {item["kind"] for item in members}
                    | ({"avatar"} if any(cls._is_avatar(item.get("settings")) for item in members) else set())
                ),
                "items": members,
                "path": first["path"],
                "workspaces": sorted({name for item in members for name in item["workspaces"]}),
                "modified": max(item["modified"] for item in members),
                "favorite": all(item["favorite"] for item in members),
                "settings": first.get("settings"),
                "reuse_id": next((item["id"] for item in members if item.get("settings")), first["id"]),
                "avatar": any(cls._is_avatar(item.get("settings")) for item in members),
                "resolution_tags": sorted({tag for item in members for tag in cls._resolution_tags(item.get("settings"))}),
            })
        return sorted(result, key=lambda item: (not item["favorite"], -item["modified"], item["name"].casefold()))

    @staticmethod
    def _is_avatar(settings):
        if not isinstance(settings, dict):
            return False
        model = " ".join(str(settings.get(key, "")) for key in ("type", "model_type", "model_filename")).lower()
        return "avatar" in model

    @staticmethod
    def _resolution_tags(settings):
        if not isinstance(settings, dict):
            return set()
        raw = str(settings.get("resolution", ""))
        match = re.search(r"(\d{2,5})\s*[x×]\s*(\d{2,5})", raw)
        if not match:
            return set()
        width, height = (int(value) for value in match.groups())
        pixels = width * height
        if pixels >= 4_200_000:
            return {"4.2MP"}
        short_edge = min(width, height)
        if short_edge >= 900:
            return {"1080p"}
        nearest = min((256, 320, 384, 480, 540, 720), key=lambda value: abs(value - short_edge))
        return {f"{nearest}p"}

    @staticmethod
    def _file_url(path):
        return "/gradio_api/file=" + quote(os.path.abspath(path), safe="")

    @classmethod
    def _preview(cls, path, kind):
        url = html.escape(cls._file_url(path), quote=True)
        if kind == "batch":
            return '<div class="wangp-library-placeholder" data-kind="batch" aria-label="Generation batch"><span class="wangp-library-batch-stack"><i></i><i></i><i></i></span></div>'
        if kind == "video":
            return f'<video src="{url}" muted playsinline loop preload="metadata" data-preview-video></video>'
        if kind == "image":
            return f'<img src="{url}" alt="" loading="lazy">'
        if kind == "audio":
            return f'<div class="wangp-library-placeholder" data-kind="audio" aria-label="Audio waveform">{icon("audio")}</div><audio src="{url}" preload="none" data-library-audio></audio>'
        if kind == "3d":
            return f'<div class="wangp-library-placeholder" data-kind="3d" aria-label="3D geometry">{icon("cube")}</div>'
        if kind == "world":
            return f'<div class="wangp-library-placeholder" data-kind="world" aria-label="Interactive world geometry">{icon("world")}</div>'
        return f'<div class="wangp-library-placeholder" data-kind="app" aria-label="App">{icon("app")}</div>'

    @classmethod
    def _media_card(cls, item, *, picker=False, selecting=False, selected_ids=None):
        name = html.escape(item["name"])
        kind = html.escape(item["kind"].upper())
        workspaces = html.escape(", ".join(item["workspaces"]))
        media_id = html.escape(item.get("id", ""), quote=True)
        media_path = html.escape(item.get("path", ""), quote=True)
        selected_ids = selected_ids or set()
        is_selected = media_id in selected_ids
        show_checkbox = picker or selecting
        checkbox = (
            f'<label class="wangp-library-select{" is-selected" if is_selected else ""}"><input type="checkbox" data-library-select="{media_id}"{" checked" if is_selected else ""}>'
            '<span>Select</span></label>'
            if show_checkbox else ""
        )
        type_icon = {
            "video": "play",
            "image": "image",
            "audio": "audio",
            "3d": "cube",
            "world": "world",
            "app": "app",
            "batch": "cube",
        }.get(item["kind"], "app")
        play_badge = (
            f'<span class="wangp-library-play-badge" aria-hidden="true">{icon("play")}</span>'
            if item["kind"] == "video"
            else ""
        )
        favorite = bool(item.get("favorite"))
        settings = item.get("settings") if isinstance(item.get("settings"), dict) else {}
        card_kinds = item.get("kinds", [item["kind"]])
        if item.get("avatar") or cls._is_avatar(settings):
            card_kinds = sorted(set(card_kinds) | {"avatar"})
        resolution_tags = item.get("resolution_tags") or cls._resolution_tags(settings)
        origin = "generated" if settings.get("model_type") else "uploaded"
        actions = ""
        if not picker and media_id:
            type_markup = (
                '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/></svg>'
                if item["kind"] == "batch" else icon(type_icon)
            )
            actions = (
                '<span class="wangp-library-type" title="' + kind + '" aria-label="' + kind + '">' + type_markup + '</span>'
                '<div class="wangp-library-actions">'
                f'<button type="button" class="{"is-favorite" if favorite else ""}" data-library-action="favorite" aria-label="{"Remove from" if favorite else "Add to"} favorites" aria-pressed="{str(favorite).lower()}">{icon("heart")}</button>'
                f'<button type="button" data-library-action="reuse" aria-label="Reuse prompt" title="Reuse prompt" {"disabled" if not item.get("settings") else ""}>{icon("reuse")}</button>'
                '<button type="button" data-library-menu-toggle aria-label="More options" title="More options">' + icon("more") + '</button>'
                '</div>'
                '<div class="wangp-library-menu" hidden>'
                '<button type="button" data-library-action="trash">Move to Trash</button>'
                '<button type="button" data-library-download-toggle>Download</button>'
                '<div class="wangp-library-download-options" hidden>'
                f'<a href="{html.escape(cls._file_url(item["path"]), quote=True)}" download="{name}">Original</a>'
                '<button type="button" disabled title="Upscaling is not available for Library items yet.">Upscaling unavailable</button>'
                '</div></div>'
            )
        batch_button = ""
        if item["kind"] == "batch":
            stack_icon = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/></svg>'
            batch_button = f'<button type="button" class="wangp-library-batch-open" data-library-batch="{media_id}" aria-label="Open batch of {len(item["items"])} items">{stack_icon}</button>'
        return (
            f'<article class="wangp-library-card{" is-batch" if item["kind"] == "batch" else ""}" data-kind="{html.escape(item["kind"], quote=True)}" data-kinds="{html.escape(" ".join(card_kinds), quote=True)}" data-origin="{origin}" data-favorite="{str(favorite).lower()}" data-resolution="{html.escape(" ".join(resolution_tags), quote=True)}" data-modified="{item.get("modified", 0)}" data-media-id="{media_id}" data-reuse-id="{html.escape(item.get("reuse_id", item.get("id", "")), quote=True)}" data-media-path="{media_path}">{checkbox}'
            f'<div class="wangp-library-preview" data-kind="{html.escape(item["kind"], quote=True)}">{cls._preview(item["path"], item["kind"])}</div>'
            f'{play_badge}{batch_button}'
            f'{actions}'
            f'<div class="wangp-library-card-info"><strong title="{name}">{name}</strong>'
            f'<span>{kind} · {workspaces}</span></div></article>'
        )

    @staticmethod
    def _collection_foreground(color):
        channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        luminance = sum(
            weight * (channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4)
            for weight, channel in zip((0.2126, 0.7152, 0.0722), channels)
        )
        return "#171717" if luminance > 0.179 else "#ffffff"

    @classmethod
    def _collection_card(cls, collection):
        color = collection.get("color", "#ff8a24")
        name = html.escape(collection["name"])
        collection_id = html.escape(collection["id"], quote=True)
        foreground = cls._collection_foreground(color)
        return (
            f'<article class="wangp-library-collection-card" data-library-collection-card '
            f'data-library-collection-id="{collection_id}" data-kind="collection" '
            f'style="--collection-color:{color};--collection-foreground:{foreground}">'
            f'<button type="button" class="wangp-library-collection-open" data-library-collection-open="{collection_id}" '
            f'aria-label="Open collection {name}"><span>Collection</span><strong>{name}</strong>'
            f'<small>{collection.get("count", 0)} items</small></button></article>'
        )

    @staticmethod
    def _empty_library_state():
        return (
            '<button type="button" class="wangp-library-empty-state" data-library-upload-empty aria-label="Upload or create media">'
            '<svg class="wangp-library-empty-eyes" viewBox="0 0 120 76" aria-hidden="true">'
            '<ellipse cx="37" cy="38" rx="29" ry="33" fill="none" stroke="currentColor" stroke-width="4"/>'
            '<ellipse cx="83" cy="38" rx="29" ry="33" fill="none" stroke="currentColor" stroke-width="4"/>'
            '<ellipse class="wangp-library-eye-pupil" cx="45" cy="38" rx="8" ry="12" fill="currentColor"/>'
            '<ellipse class="wangp-library-eye-pupil wangp-library-eye-pupil-second" cx="91" cy="38" rx="8" ry="12" fill="currentColor"/>'
            '</svg>'
            '<span>Nothing to see, start creating or drop media</span>'
            '</button>'
        )

    @staticmethod
    def _selection_controls(collections):
        options = "".join(
            f'<option value="{html.escape(item["id"], quote=True)}">{html.escape(item["name"])}</option>'
            for item in collections
        )
        return (
            '<div class="wangp-library-selection-toolbar" data-library-selection-toolbar hidden>'
            '<span data-library-selection-count>0 selected</span>'
            '<div><button type="button" data-library-selection-create-open>Create collection</button>'
            f'<button type="button" data-library-selection-add-open{" disabled" if not collections else ""}>Add to existing collection</button>'
            '<button type="button" data-library-selection-cancel aria-label="Cancel selection">Cancel</button></div>'
            '</div>'
            '<div class="wangp-library-modal-backdrop" data-library-create-dialog hidden>'
            '<form class="wangp-library-modal" data-library-create-form role="dialog" aria-modal="true" aria-labelledby="wangp-library-create-title">'
            '<button type="button" class="wangp-library-modal-close" data-library-dialog-close aria-label="Close">×</button>'
            '<h2 id="wangp-library-create-title">Create collection</h2>'
            '<label>Collection name<input type="text" name="name" maxlength="100" required placeholder="Name your collection" data-library-collection-name></label>'
            '<label>Collection color<input type="color" name="color" value="#ff8a24" data-library-collection-color></label>'
            '<div class="wangp-library-modal-actions"><button type="button" data-library-dialog-close>Cancel</button>'
            '<button type="submit">Create collection</button></div></form></div>'
            '<div class="wangp-library-modal-backdrop" data-library-add-dialog hidden>'
            '<form class="wangp-library-modal" data-library-add-form role="dialog" aria-modal="true" aria-labelledby="wangp-library-add-title">'
            '<button type="button" class="wangp-library-modal-close" data-library-dialog-close aria-label="Close">×</button>'
            '<h2 id="wangp-library-add-title">Add to collection</h2>'
            '<label>Choose a collection<select name="collection" required data-library-collection-select>'
            '<option value="" selected disabled>Choose a collection</option>' + options + '</select></label>'
            '<div class="wangp-library-modal-actions"><button type="button" data-library-dialog-close>Cancel</button>'
            '<button type="submit">Add selected media</button></div></form></div>'
        )

    def _render_library(self, state, *, picker=False, batch_id=None, selecting=False, selected_ids=None):
        store = self._store(state)
        store.purge_expired()
        workspaces = self._workspace_store(state)
        selected_ids = selected_ids or set()
        raw_media = [item for item in store.media_items(workspaces) if item.get("kind") != "app"]
        if batch_id:
            batch = next((item for item in self._group_batches(raw_media) if item.get("batch_id") == batch_id), None)
            if batch is None:
                return '<section class="wangp-library-batch-detail"><p class="wangp-library-empty">This batch is no longer available.</p></section>'
            cards = "".join(self._media_card(item, picker=picker, selecting=selecting, selected_ids=selected_ids) for item in batch["items"])
            return (
                '<section class="wangp-library-batch-detail">'
                '<button type="button" class="wangp-library-back" data-library-batch-back aria-label="Back to Library">← <span>Back</span></button>'
                f'<h2>{html.escape(batch["name"])}</h2>'
                f'<div class="wangp-library-grid">{cards}</div></section>'
            )
        media = raw_media if picker else self._group_batches(raw_media)
        cards = "".join(self._media_card(item, picker=picker, selecting=selecting, selected_ids=selected_ids) for item in media)
        collections = [] if picker else store.collections()
        collection_cards = "".join(self._collection_card(item) for item in collections)
        collection_section = (
            '<section class="wangp-library-collection-section" data-library-collection-section hidden>'
            '<h2>Collections</h2><div class="wangp-library-collections-grid">'
            + collection_cards + '</div></section>'
            if collection_cards else ""
        )
        toolbar = self._selection_controls(collections) if picker else ""
        return (
            f'<section class="wangp-library{" is-picker" if picker else ""}{" is-selecting" if selecting else ""}" id="wangp-library-grid">'
            f'{self._empty_library_state() if not media else ""}'
            f'<div class="wangp-library-grid">{cards}</div>'
            f'{collection_section}{toolbar}</section>'
        )

    @staticmethod
    def _parse_ids(value):
        try:
            payload = json.loads(value or "[]")
        except (TypeError, json.JSONDecodeError) as error:
            raise ValueError("Invalid media selection.") from error
        ids = payload.get("ids") if isinstance(payload, dict) else payload
        if not isinstance(ids, list) or any(not isinstance(item, str) for item in ids):
            raise ValueError("Invalid media selection.")
        return list(dict.fromkeys(ids))

    def _render_collection_detail(self, collection_id, state, selecting=False, selected_ids=None):
        if not collection_id:
            return ""
        selected_ids = selected_ids or set()
        collection = self._store(state).collection(collection_id)
        name = html.escape(collection["name"])
        color = collection.get("color", "#ff8a24")
        foreground = self._collection_foreground(color)
        cards = "".join(
            self._media_card({
                "name": item["name"],
                "kind": item["kind"],
                "path": item["path"],
                "workspaces": ["Collection copy"],
            }, selecting=selecting, selected_ids=selected_ids)
            for item in collection["items"]
            if item.get("kind") != "app"
        )
        if not cards:
            cards = '<p class="wangp-library-empty">This collection is empty.</p>'
        return (
            f'<section class="wangp-library-collection-detail" style="--collection-color:{color};--collection-foreground:{foreground}">'
            '<div class="wangp-library-collection-detail-header">'
            '<button type="button" class="wangp-library-back" data-library-collection-back aria-label="Back to Library">← <span>Back</span></button>'
            f'<h2>{name}</h2>'
            '</div>'
            f'<div class="wangp-library-grid">{cards}</div></section>'
        )

    def create_library_ui(self):
        initial_state = self.state.value
        self._store(initial_state)
        self.library_upload = gr.File(
            label="",
            file_count="multiple",
            type="filepath",
            file_types=[
                "image", "video", ".wav", ".mp3", ".aac", ".flac", ".m4a", ".ogg", ".opus", ".wma",
                ".glb", ".obj", ".ply", ".stl", ".wgpworld",
            ],
            visible=False,
            elem_id="wangp-library-upload",
            elem_classes=["wangp-library-upload-control"],
        )
        self.library_content = gr.HTML(
            self._render_library(initial_state),
            elem_id="wangp-library-content",
        )
        self.library_selection_state = gr.State({"mode": False, "ids": []})
        self.library_action_input = gr.Textbox(visible=False, elem_id="wangp_library_action")
        self.library_status = gr.Markdown(elem_id="wangp-library-status", elem_classes=["wangp-library-toast"])
        upload_event = self.library_upload.change(
            fn=self._import_media,
            inputs=[self.library_upload, self.state],
            outputs=[self.library_status, self.library_content],
            queue=False,
            show_progress="hidden",
        )

        self.library_action_input.change(
            fn=self._handle_library_action,
            inputs=[self.library_action_input, self.state, self.library_selection_state],
            outputs=[self.library_content, self.library_status, self.library_selection_state],
            queue=False,
            show_progress="hidden",
        )

    def _handle_library_action(self, payload, state, selection_state):
        try:
            request = json.loads(payload)
        except (TypeError, json.JSONDecodeError) as error:
            raise ValueError("Invalid Library action.") from error
        if not isinstance(request, dict):
            raise ValueError("Unknown Library action.")
        action = request.get("action")
        selecting = bool(selection_state.get("mode")) if isinstance(selection_state, dict) else False
        selected_ids = set(selection_state.get("ids", [])) if isinstance(selection_state, dict) else set()
        if action == "pick":
            return self._library_action_result(state, picker=True, selection_state={"mode": True, "ids": []})
        if action in ("cancel_selection", "batch_close", "collection_back"):
            return self._library_action_result(state, selection_state={"mode": False, "ids": []})
        if action == "toggle_selection":
            new_mode = not selecting
            return self._library_action_result(state, selecting=new_mode, selected_ids=selected_ids, selection_state={"mode": new_mode, "ids": list(selected_ids)})
        if action == "select_media":
            media_id = request.get("id")
            selected = bool(request.get("selected"))
            if selected:
                selected_ids.add(media_id)
            else:
                selected_ids.discard(media_id)
            return self._library_action_result(state, selecting=selecting, selected_ids=selected_ids, selection_state={"mode": selecting, "ids": list(selected_ids)})
        store = self._store(state)
        workspaces = self._workspace_store(state)
        if action == "batch_open":
            batch_id = request.get("id")
            batches = self._group_batches(store.media_items(workspaces))
            if not isinstance(batch_id, str) or not any(item.get("batch_id") == batch_id for item in batches):
                raise ValueError("This generation batch is no longer available.")
            return self._library_action_result(state, content=self._render_library(state, batch_id=batch_id, selecting=selecting, selected_ids=selected_ids), selection_state={"mode": selecting, "ids": list(selected_ids)})
        if action == "collection_open":
            collection_id = request.get("id")
            if not isinstance(collection_id, str):
                raise ValueError("This collection is no longer available.")
            content = self._render_collection_detail(collection_id, state, selecting=selecting, selected_ids=selected_ids)
            if not content:
                raise ValueError("This collection is no longer available.")
            return self._library_action_result(state, content=content, selection_state={"mode": selecting, "ids": list(selected_ids)})
        if action in ("create_collection", "add_to_collection"):
            selected = self._parse_ids(json.dumps({"ids": request.get("ids")}))
            if action == "create_collection":
                collection = store.create_collection(
                    workspaces,
                    request.get("name"),
                    selected,
                    request.get("color", "#ff8a24"),
                )
                message = f'Created **{collection["name"]}** with {len(collection["items"])} copied media item(s).'
            else:
                collection = store.add_to_collection(workspaces, request.get("collection_id"), selected)
                message = f'Added selected media to **{collection["name"]}** as independent copies.'
            return self._library_action_result(state, message=message, selection_state={"mode": False, "ids": []})
        media_id = request.get("id")
        batch_items = None
        if isinstance(media_id, str) and media_id.startswith("batch-"):
            batch = next(
                (item for item in self._group_batches(store.media_items(workspaces)) if item.get("batch_id") == media_id),
                None,
            )
            if batch is None:
                raise ValueError("This generation batch is no longer available.")
            batch_items = batch["items"]
        if action == "favorite":
            favorite = request.get("favorite")
            for item in batch_items or [{"id": media_id}]:
                store.set_favorite(workspaces, item["id"], favorite)
            message = "Added to favorites." if favorite else "Removed from favorites."
        elif action == "trash":
            store.trash_media(workspaces, [item["id"] for item in batch_items] if batch_items else [media_id])
            message = "Moved batch to Trash." if batch_items else "Moved to Trash."
        else:
            raise ValueError("Unknown Library action.")
        return self._library_action_result(state, message=message, selecting=selecting, selected_ids=selected_ids, selection_state={"mode": selecting, "ids": list(selected_ids)})

    def _library_action_result(self, state, *, picker=False, content=None, message="", selecting=False, selected_ids=None, selection_state=None):
        selected_ids = selected_ids or set()
        if selection_state is None:
            selection_state = {"mode": selecting, "ids": list(selected_ids)}
        return (
            content if content is not None else self._render_library(state, picker=picker, selecting=selection_state["mode"], selected_ids=set(selection_state.get("ids", []))),
            message,
            selection_state,
        )

    def _render_trash(self, state):
        store = self._store(state)
        store.purge_expired()
        items = store.trash_items()
        if not items:
            return '<section class="wangp-trash"><p class="wangp-library-empty">Trash is empty. Deleted media and collections are kept for 15 days.</p></section>'
        now = datetime.now().timestamp()
        cards = []
        for item in items:
            deleted = datetime.fromtimestamp(item["deleted_at"]).strftime("%b %d, %Y")
            days_left = max(0, math.ceil((item["deleted_at"] + TRASH_RETENTION_DAYS * 86400 - now) / 86400))
            label = "Collection" if item["kind"] == "collection" else html.escape(item.get("media_kind", "media").upper())
            description = (
                f'{item.get("count", 0)} copied item(s)'
                if item["kind"] == "collection"
                else f'{label} · {html.escape(item.get("collection_name") or "Library media")}'
            )
            cards.append(
                '<article class="wangp-trash-card">'
                f'<label><input type="checkbox" data-trash-select="{item["id"]}"><span>Select</span></label>'
                f'<div><strong>{html.escape(item["name"])}</strong><span>{description}</span>'
                f'<small>Deleted {deleted} · {days_left} day(s) left</small></div></article>'
            )
        return '<section class="wangp-trash-grid">' + "".join(cards) + "</section>"

    def create_trash_ui(self):
        initial_state = self.state.value
        gr.Markdown("# Trash")
        gr.Markdown(f"Deleted media and collection copies are automatically removed after {TRASH_RETENTION_DAYS} days.")
        self.trash_selection_state = gr.State([])
        self.trash_selection_input = gr.Textbox(visible=False, elem_id="wangp_trash_selected")
        self.trash_content = gr.HTML(self._render_trash(initial_state), elem_id="wangp-trash-content")
        self.trash_status = gr.Markdown()
        with gr.Row(elem_classes=["wangp-trash-dock"], visible=False) as self.trash_dock:
            self.trash_selection_label = gr.Markdown("0 selected")
            self.restore_trash_button = gr.Button("Restore Selected", variant="primary")
            self.permanently_delete_button = gr.Button("Delete Permanently")
        self.refresh_trash_button = gr.Button("Refresh Trash")
        self.trash_expiry_timer = gr.Timer(value=3600, active=True)
        self.trash_expiry_timer.tick(
            fn=self._render_trash,
            inputs=[self.state],
            outputs=[self.trash_content],
            show_progress="hidden",
        )

        self.trash_selection_input.change(
            fn=self._handle_trash_selection,
            inputs=[self.trash_selection_input],
            outputs=[self.trash_selection_state, self.trash_dock, self.trash_selection_label],
            show_progress="hidden",
        )
        self.restore_trash_button.click(
            fn=self._restore_trash,
            inputs=[self.trash_selection_state, self.state],
            outputs=[self.trash_content, self.trash_selection_state, self.trash_dock, self.library_content, self.trash_status],
        )
        self.permanently_delete_button.click(
            fn=self._permanently_delete_trash,
            inputs=[self.trash_selection_state, self.state],
            outputs=[self.trash_content, self.trash_selection_state, self.trash_dock, self.library_content, self.trash_status],
        )
        self.refresh_trash_button.click(
            fn=self._refresh_trash,
            inputs=[self.state],
            outputs=[self.trash_content, self.trash_selection_state, self.trash_dock, self.trash_status],
            show_progress="hidden",
        )
        self.on_tab_outputs = [self.library_content, self.trash_content]

    def _import_media(self, uploads, state):
        if not uploads:
            return "", gr.update()
        gen = self.get_gen_info(state)
        host = host_for_gen(gen)
        if host is None or host.workspaces is None or not host.workspace_id:
            raise RuntimeError("Uploaded media needs an active WanGP workspace.")
        store = self._store(state)
        upload_root = store.root / "uploads"
        imported = []
        for upload in uploads if isinstance(uploads, list) else [uploads]:
            path = upload if isinstance(upload, str) else getattr(upload, "path", None)
            original_name = getattr(upload, "orig_name", None) or getattr(upload, "name", None)
            if not path and isinstance(upload, dict):
                path = upload.get("path")
                original_name = original_name or upload.get("orig_name")
            if not isinstance(path, str) or not Path(path).is_file():
                raise ValueError("An uploaded Library file is no longer available.")
            suffix = Path(original_name or path).suffix.lower()
            kind = get_media_kind(original_name or path)
            if suffix in (".glb", ".obj", ".ply", ".stl"):
                from shared.utils.mesh_outputs import import_mesh_file
                saved_path, _ = import_mesh_file(path, upload_root, filename=original_name)
            else:
                if kind is None:
                    raise ValueError(f"Unsupported Library media type: {suffix or Path(path).name}")
                saved_path, _ = persist_gallery_import(path, upload_root, filename=original_name)
            if host.workspaces.media_dir(host.workspace_id) is not None:
                saved_path = host.workspaces.adopt(host.workspace_id, [saved_path])[0]
            source = source_for_path(saved_path)
            if source is None:
                raise ValueError(f"Unsupported Library media type: {Path(saved_path).suffix}")
            paths = gen.setdefault(source.files_key, [])
            settings = gen.setdefault(source.settings_key, [])
            while len(settings) < len(paths):
                settings.append(None)
            if saved_path not in paths:
                from shared.utils.media_settings import read_media_settings
                media_kind = get_media_kind(saved_path)
                metadata = read_media_settings(saved_path, media_kind) if media_kind else None
                paths.append(saved_path)
                settings.append(metadata)
                imported.append(saved_path)
        host.workspaces.save(host.workspace_id, capture_gallery(gen))
        count = len(imported)
        message = f"Added {count} file{'s' if count != 1 else ''} to the Library." if count else "Those files are already in the Library."
        return message, gr.update(value=self._render_library(state))

    def _handle_trash_selection(self, value):
        selected = self._parse_ids(value)
        return selected, gr.update(visible=bool(selected)), f"{len(selected)} selected"

    def _refresh_trash(self, state):
        return self._render_trash(state), [], gr.update(visible=False), ""

    def _restore_trash(self, selected, state):
        if not selected:
            raise ValueError("Select at least one Trash item to restore.")
        store = self._store(state)
        restored = [store.restore(item_id) for item_id in selected]
        return (
            self._render_trash(state),
            [],
            gr.update(visible=False),
            self._render_library(state),
            f"Restored {len(restored)} item(s).",
        )

    def _permanently_delete_trash(self, selected, state):
        if not selected:
            raise ValueError("Select at least one Trash item to delete permanently.")
        store = self._store(state)
        for item_id in selected:
            store.permanently_delete(item_id)
        return (
            self._render_trash(state),
            [],
            gr.update(visible=False),
            self._render_library(state),
            f"Permanently deleted {len(selected)} Trash item(s).",
        )

    def on_tab_select(self, state):
        return (
            gr.update(value=self._render_library(state)),
            gr.update(value=self._render_trash(state)),
        )
