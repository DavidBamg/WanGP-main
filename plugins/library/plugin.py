import html
import json
import math
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import gradio as gr

from shared.gradio.app_icons import icon
from shared.utils.media_library import MediaLibraryStore, TRASH_RETENTION_DAYS
from shared.utils.plugins import WAN2GPPlugin
from shared.utils.workspace_storage import host_for_gen


class MediaLibraryPlugin(WAN2GPPlugin):
    def __init__(self):
        super().__init__()
        self.name = "Library"
        self.version = "1.0.0"
        self.description = "Browse saved media, create collections, and recover recently deleted items."
        self._stores = {}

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
        root = self._workspace_store(state).root / ".media_library"
        key = str(root)
        if key not in self._stores:
            self._stores[key] = MediaLibraryStore(root)
        return self._stores[key]

    @staticmethod
    def _file_url(path):
        return "/gradio_api/file=" + quote(os.path.abspath(path), safe="")

    @classmethod
    def _preview(cls, path, kind):
        url = html.escape(cls._file_url(path), quote=True)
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
    def _media_card(cls, item, *, picker=False):
        name = html.escape(item["name"])
        kind = html.escape(item["kind"].upper())
        workspaces = html.escape(", ".join(item["workspaces"]))
        media_id = html.escape(item.get("id", ""), quote=True)
        media_path = html.escape(item.get("path", ""), quote=True)
        checkbox = (
            f'<label class="wangp-library-select"><input type="checkbox" data-library-select="{item["id"]}">'
            '<span>Select</span></label>'
            if picker else ""
        )
        type_icon = {
            "video": "play",
            "image": "image",
            "audio": "audio",
            "3d": "cube",
            "world": "world",
            "app": "app",
        }.get(item["kind"], "app")
        play_badge = (
            f'<span class="wangp-library-play-badge" aria-hidden="true">{icon("play")}</span>'
            if item["kind"] == "video"
            else ""
        )
        favorite = bool(item.get("favorite"))
        actions = ""
        if not picker and media_id:
            actions = (
                '<span class="wangp-library-type" title="' + kind + '" aria-label="' + kind + '">' + icon(type_icon) + '</span>'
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
        return (
            f'<article class="wangp-library-card" data-kind="{html.escape(item["kind"], quote=True)}" data-media-id="{media_id}" data-media-path="{media_path}">{checkbox}'
            f'<div class="wangp-library-preview">{cls._preview(item["path"], item["kind"])}</div>'
            f'{play_badge}'
            f'{actions}'
            f'<div class="wangp-library-card-info"><strong title="{name}">{name}</strong>'
            f'<span>{kind} · {workspaces}</span></div></article>'
        )

    def _render_library(self, state, *, picker=False):
        store = self._store(state)
        store.purge_expired()
        media = store.media_items(self._workspace_store(state))
        if not media:
            return (
                '<section class="wangp-library-empty-state" role="status">'
                '<svg class="wangp-library-empty-eyes" viewBox="0 0 120 76" aria-hidden="true">'
                '<ellipse cx="37" cy="38" rx="29" ry="33" fill="none" stroke="currentColor" stroke-width="4"/>'
                '<ellipse cx="83" cy="38" rx="29" ry="33" fill="none" stroke="currentColor" stroke-width="4"/>'
                '<ellipse class="wangp-library-eye-pupil" cx="45" cy="38" rx="8" ry="12" fill="currentColor"/>'
                '<ellipse class="wangp-library-eye-pupil wangp-library-eye-pupil-second" cx="91" cy="38" rx="8" ry="12" fill="currentColor"/>'
                '</svg>'
                '<p>Nothing to see, start creating or drop media</p>'
                '</section>'
            )
        cards = "".join(self._media_card(item, picker=picker) for item in media)
        return (
            f'<section class="wangp-library{" is-picker" if picker else ""}" id="wangp-library-grid">'
            f'<div class="wangp-library-grid">{cards}</div></section>'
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

    @staticmethod
    def _collection_choices(store):
        return [(item["name"], item["id"]) for item in store.collections()]

    def _render_collection_detail(self, collection_id, state):
        if not collection_id:
            return ""
        collection = self._store(state).collection(collection_id)
        cards = "".join(
            self._media_card({
                "name": item["name"],
                "kind": item["kind"],
                "path": item["path"],
                "workspaces": ["Collection copy"],
            })
            for item in collection["items"]
        )
        if not cards:
            cards = '<p class="wangp-library-empty">This collection is empty.</p>'
        return (
            '<section class="wangp-library-collection-detail">'
            f'<h3>{html.escape(collection["name"])}</h3>'
            f'<div class="wangp-library-grid">{cards}</div></section>'
        )

    def create_library_ui(self):
        initial_state = self.state.value
        store = self._store(initial_state)
        choices = self._collection_choices(store)
        gr.Markdown("# Library", elem_classes=["wangp-library-heading"])
        gr.Markdown(
            "Saved video, image, audio, and other media from all workspaces.",
            elem_classes=["wangp-library-description"],
        )
        self.library_mode_state = gr.State(False)
        self.library_selection_state = gr.State([])
        self.library_content = gr.HTML(
            self._render_library(initial_state),
            elem_id="wangp-library-content",
        )
        self.library_action_input = gr.Textbox(visible=False, elem_id="wangp_library_action")
        self.library_selection_input = gr.Textbox(visible=False, elem_id="wangp_library_selected")
        self.library_status = gr.Markdown()

        with gr.Column(elem_classes=["wangp-library-dock"], visible=False) as self.library_dock:
            with gr.Row():
                self.selection_label = gr.Markdown("0 selected")
                self.collection_name_input = gr.Textbox(
                    label="Collection name",
                    placeholder="Name your collection",
                    scale=2,
                )
                self.create_collection_button = gr.Button("Create Collection", variant="primary")
                self.show_existing_button = gr.Button("Add to Existing")
                self.trash_selected_button = gr.Button("Move to Trash")
                self.cancel_selection_button = gr.Button("Done")
            with gr.Row(visible=False) as self.add_existing_row:
                self.existing_collection_dropdown = gr.Dropdown(
                    label="Choose a collection",
                    choices=choices,
                    value=None,
                    scale=2,
                )
                self.confirm_add_button = gr.Button("Add Selected Media")

        with gr.Column(elem_classes=["wangp-library-collections"]):
            gr.Markdown("### Collections")
            with gr.Row():
                self.collection_dropdown = gr.Dropdown(
                    label="Your collections",
                    choices=choices,
                    value=None,
                    scale=2,
                )
                self.delete_collection_button = gr.Button("Move Collection to Trash")
            self.collection_detail = gr.HTML()

        self.library_action_input.change(
            fn=self._handle_library_action,
            inputs=[self.library_action_input, self.state],
            outputs=[
                self.library_content,
                self.library_mode_state,
                self.library_selection_state,
                self.library_dock,
                self.add_existing_row,
                self.library_status,
            ],
            show_progress="hidden",
        )
        self.library_selection_input.change(
            fn=self._handle_library_selection,
            inputs=[self.library_selection_input, self.library_mode_state],
            outputs=[self.library_selection_state, self.library_dock, self.selection_label],
            show_progress="hidden",
        )
        self.create_collection_button.click(
            fn=self._create_collection,
            inputs=[self.collection_name_input, self.library_selection_state, self.state],
            outputs=self._library_operation_outputs(),
        )
        self.show_existing_button.click(
            fn=self._show_existing_collections,
            inputs=[self.state],
            outputs=[self.existing_collection_dropdown, self.confirm_add_button, self.add_existing_row, self.library_status],
            show_progress="hidden",
        )
        self.confirm_add_button.click(
            fn=self._add_to_collection,
            inputs=[self.existing_collection_dropdown, self.library_selection_state, self.state],
            outputs=self._library_operation_outputs(),
        )
        self.trash_selected_button.click(
            fn=self._trash_selected_media,
            inputs=[self.library_selection_state, self.state],
            outputs=self._library_operation_outputs(),
        )
        self.cancel_selection_button.click(
            fn=self._cancel_selection,
            inputs=[self.state],
            outputs=[
                self.library_content,
                self.library_mode_state,
                self.library_selection_state,
                self.library_dock,
                self.add_existing_row,
                self.library_status,
            ],
            show_progress="hidden",
        )
        self.collection_dropdown.change(
            fn=self._render_collection_detail,
            inputs=[self.collection_dropdown, self.state],
            outputs=[self.collection_detail],
            show_progress="hidden",
        )
        self.delete_collection_button.click(
            fn=self._delete_collection,
            inputs=[self.collection_dropdown, self.state],
            outputs=[
                self.library_content,
                self.collection_dropdown,
                self.collection_detail,
                self.library_status,
            ],
        )

    def _library_operation_outputs(self):
        return [
            self.library_content,
            self.library_mode_state,
            self.library_selection_state,
            self.library_dock,
            self.add_existing_row,
            self.collection_name_input,
            self.existing_collection_dropdown,
            self.library_status,
            self.collection_dropdown,
            self.collection_detail,
        ]

    def _handle_library_action(self, payload, state):
        try:
            request = json.loads(payload)
        except (TypeError, json.JSONDecodeError) as error:
            raise ValueError("Invalid Library action.") from error
        if not isinstance(request, dict):
            raise ValueError("Unknown Library action.")
        if request.get("action") == "pick":
            return (
                self._render_library(state, picker=True),
                True,
                [],
                gr.update(visible=False),
                gr.update(visible=False),
                "",
            )
        store = self._store(state)
        workspaces = self._workspace_store(state)
        if request.get("action") == "favorite":
            favorite = request.get("favorite")
            store.set_favorite(workspaces, request.get("id"), favorite)
            message = "Added to favorites." if favorite else "Removed from favorites."
        elif request.get("action") == "trash":
            store.trash_media(workspaces, [request.get("id")])
            message = "Moved to Trash."
        else:
            raise ValueError("Unknown Library action.")
        return (
            self._render_library(state),
            False,
            [],
            gr.update(visible=False),
            gr.update(visible=False),
            message,
        )

    def _handle_library_selection(self, value, picker_mode):
        selected = self._parse_ids(value)
        return (
            selected,
            gr.update(visible=bool(selected) and bool(picker_mode)),
            f"{len(selected)} selected",
        )

    def _finish_library_operation(self, state, message):
        store = self._store(state)
        return (
            self._render_library(state),
            False,
            [],
            gr.update(visible=False),
            gr.update(visible=False),
            gr.update(value=""),
            gr.update(visible=False, value=None),
            message,
            gr.update(choices=self._collection_choices(store), value=None),
            "",
        )

    def _create_collection(self, name, selected, state):
        collection = self._store(state).create_collection(
            self._workspace_store(state), name, selected
        )
        return self._finish_library_operation(
            state, f'Created **{collection["name"]}** with {len(collection["items"])} copied media item(s).'
        )

    def _show_existing_collections(self, state):
        choices = self._collection_choices(self._store(state))
        if not choices:
            return gr.update(choices=[], value=None), gr.update(visible=False), gr.update(), "Create a collection first."
        return (
            gr.update(choices=choices, value=None, visible=True),
            gr.update(visible=True),
            gr.update(visible=True),
            "",
        )

    def _add_to_collection(self, collection_id, selected, state):
        collection = self._store(state).add_to_collection(
            self._workspace_store(state), collection_id, selected
        )
        return self._finish_library_operation(
            state, f'Added selected media to **{collection["name"]}** as independent copies.'
        )

    def _trash_selected_media(self, selected, state):
        trashed = self._store(state).trash_media(self._workspace_store(state), selected)
        return self._finish_library_operation(state, f"Moved {len(trashed)} media item(s) to Trash.")

    def _cancel_selection(self, state):
        return self._render_library(state), False, [], gr.update(visible=False), gr.update(visible=False), ""

    def _delete_collection(self, collection_id, state):
        record = self._store(state).trash_collection(collection_id)
        store = self._store(state)
        return (
            self._render_library(state),
            gr.update(choices=self._collection_choices(store), value=None),
            "",
            f'Moved collection **{record["name"]}** and its copies to Trash. Original media was not changed.',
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
