# Copyright (c) 2026 DeepBeepMeep - part of WanGP, WanGP Community License 2.0 (see LICENSE.txt)
"""App navigation over the native Gradio tabs, retaining their event contracts."""
import json
from html import escape
from pathlib import Path
from threading import Lock

import gradio as gr
from shared.gradio.app_icons import ICONS, icon
from shared.utils.bundled_apps import FEATURED_APPS, VISITED_KEY, review_featured_app, visit_featured_app
from shared.utils.plugins import SYSTEM_PLUGINS, plugin_navigation

ASSETS = Path(__file__).parent


class AppBar:
    def __init__(self, app, tabs, state):
        self.app, self.tabs, self.state = app, tabs, state
        self.config = app.plugin_manager.server_config
        self.filename = app.plugin_manager.server_config_filename
        self.entries = []
        self._default_lock = Lock()
        tabs.elem_classes = [*(tabs.elem_classes or []), "wangp-native-app-tabs"]
        self.component = gr.HTML(elem_id="wangp-app-bar")
        self.component.parent.children.remove(self.component)
        self.component.parent = tabs.parent
        tabs.parent.children.insert(tabs.parent.children.index(tabs), self.component)
        with gr.Column(visible=False) as controls:
            self.route = gr.Textbox(elem_id="wangp_app_route")
            self.review = gr.Textbox(elem_id="wangp_app_review")
            self.refresh = gr.Textbox(elem_id="wangp_app_refresh")
            self.visited = gr.Textbox(value="[]")
        controls.parent.children.remove(controls)
        controls.parent = tabs.parent
        tabs.parent.children.append(controls)

    @staticmethod
    def stylesheet():
        return f'<style id="wangp-app-bar-styles">{ASSETS.joinpath("app_bar.css").read_text(encoding="utf-8")}</style>'

    def bind(self):
        plugin_tabs = {f"plugin_{tab.id}": (pid, tab) for pid, plugin in self.app.plugin_manager.plugins.items() for tab in plugin.tabs.values()}
        for tab in self.tabs.children:
            if not isinstance(tab, gr.Tab):
                continue
            # An explicit id also makes tabs declared directly by extensions routable.
            if tab.id is None:
                tab.id = f"app_tab_{tab._id}"
            pid, declaration = plugin_tabs.get(tab.id, (str(tab.id), None))
            navigation = plugin_navigation(pid, self.app.plugin_manager.plugins[pid]) if declaration else None
            if navigation and navigation.tab_id != tab.id:
                navigation = None
            self.entries.append(dict(id=str(tab.id), label=tab.label, plugin=pid, icon=declaration.icon if declaration else None, plugin_tab=declaration is not None, navigation=navigation, panel=tab.elem_id or "", visible=tab.visible))
            tab.select(fn=None, js=f"() => window.WanGPAppBar?.selected({json.dumps(str(tab.id))})")
            if pid in FEATURED_APPS:
                tab.select(fn=self._visit, inputs=[gr.State(pid)], outputs=[self.visited], queue=False, show_progress="hidden")
        self.root = gr.context.get_blocks_context().root_block
        self.component.value = self.render()
        css_path = str((ASSETS / "app_bar.css").resolve())
        self.root.head += f'<script>window.WanGPAppBarCssPath={json.dumps(css_path)};</script>'
        self.root.head += f'<script>{ASSETS.joinpath("app_bar.js").read_text(encoding="utf-8")}</script>'
        self.root.load(fn=None, js="() => {" + ASSETS.joinpath("app_navigation.js").read_text(encoding="utf-8") + "window.WanGPAppBar.refresh(); }")
        self.route.change(fn=None, inputs=[self.route], js="(value) => window.WanGPAppBar.commitRoute(value)")
        self.visited.change(fn=None, inputs=[self.visited], js="(value) => window.WanGPAppBar.visited(value)")
        manager = self.app.plugin_manager.plugins["plugin_manager"]
        self.review.change(fn=self._review, inputs=[self.review], outputs=manager.on_tab_outputs, show_progress="hidden").then(fn=None, inputs=[self.review], js="(value) => window.WanGPAppBar.reviewed(value)")
        self.refresh.change(fn=lambda _: manager.refresh_html(), inputs=[self.refresh], outputs=manager.on_tab_outputs, queue=False, show_progress="hidden").then(fn=None, js="() => window.WanGPAppBar?.refresh()")

    def _review(self, value):
        action = json.loads(value)
        if action["action"] not in ("keep", "remove"):
            raise ValueError("Unknown app review action")
        review_featured_app(self.config, self.filename, action["plugin"], action["action"] == "keep")
        manager = self.app.plugin_manager.plugins["plugin_manager"]
        return manager.refresh_html()

    def _visit(self, plugin_id):
        if visit_featured_app(self.config, self.filename, plugin_id):
            self.refresh_default()
            return json.dumps(self.config[VISITED_KEY])
        return gr.skip()

    def refresh_default(self):
        # Gradio serves new pages from its serialized Blocks config. A session output
        # alone would leave new pages showing the startup order and badges.
        with self._default_lock:
            html = self.render()
            self.component.value = html
            component = next(c for c in self.root.config["components"] if c["id"] == self.component._id)
            component["props"]["value"] = html
            return html

    def render(self):
        order = {pid: index for index, pid in enumerate(self.config.get("enabled_plugins", []))}
        enabled = set(order)
        visited = set(self.config.get(VISITED_KEY, []))
        plugin_manager = self.app.plugin_manager.plugins["plugin_manager"]
        local_plugin_ids = plugin_manager._get_local_plugin_ids()
        enableable_plugin_ids = plugin_manager._get_local_plugin_ids(compatible_only=True)
        apps, manager_entry, bottom_entries, trash_entry = [], None, [], None
        # Enabled Plugins take the places of their tabs in their saved order, which may have changed since the tabs were created.
        reordered = iter(sorted((entry for entry in self.entries if entry["plugin"] in order), key=lambda entry: order[entry["plugin"]]))
        entries = [next(reordered) if entry["plugin"] in order else entry for entry in self.entries]
        entries.sort(key=lambda entry: (
            0 if entry["id"] == "plugin_library" else
            1 if entry["id"] == "media_gen" else
            2 + order.get(entry["plugin"], len(order)) if entry["plugin"] not in ("configuration", "plugin_manager", "guides", "about") else
            100 + self.entries.index(entry)
        ))
        for entry in entries:
            pid, target, label = entry["plugin"], entry["id"], entry["label"]
            disabled_local_plugin = pid not in SYSTEM_PLUGINS and pid not in enabled and (
                entry["plugin_tab"] or pid in local_plugin_ids
            )
            if pid in ("models_manager", "about") or disabled_local_plugin:
                continue
            label = {
                "media_gen": "Media",
                "downloads": "LORA",
                "video_mask_creator": "Mask",
                "plugin_manager": "Apps & Plugin",
                "configuration": "Settings",
                "guides": "Info",
            }.get(pid, label)
            tooltip = {
                "configuration": "Settings — application configuration",
                "plugin_manager": "Apps & Plugin",
                "guides": "Info — guides and About",
            }.get(pid, label)
            shortcut = {"configuration": "C", "plugin_manager": "P", "guides": "I"}.get(pid)
            hint = f' title="{escape(tooltip, quote=True)} [Alt+{shortcut}]" aria-keyshortcuts="Alt+{shortcut}"' if shortcut else f' title="{escape(tooltip, quote=True)}"'
            icon_aliases = {
                "library": "library",
                "downloads": "lora",
                "video_mask_creator": "mask",
                "plugin_manager": "apps",
                "configuration": "settings",
                "guides": "info",
                "sampleplugin": "sample",
            }
            icon_name = {
                "plugin_library": "library",
                "plugin_library_trash": "trash",
                "media_gen": "media_gen",
            }.get(target, icon_aliases.get(pid.lower(), pid.lower()))
            svg = icon(icon_name) if icon_name in ICONS else entry["icon"] or icon("apps")
            new = pid in FEATURED_APPS and pid not in visited
            intro_pending = new
            badge = f'<span class="app-bar-new{ "" if new else " is-seen"}" aria-hidden="{str(not new).lower()}">New!</span>' if pid in FEATURED_APPS else ''
            navigation = entry['navigation']
            navigation_data = f' data-app-url="{escape(navigation.path, quote=True)}" data-app-fullscreen="{str(navigation.fullscreen).lower()}" data-app-panel="{escape(entry["panel"], quote=True)}"' if navigation else ''
            initial_state = "" if entry["visible"] else " hidden"
            if target == self.tabs.selected:
                initial_state += ' aria-current="page"'
            button = f'<button type="button" class="app-bar-link" data-app-route="{escape(target, quote=True)}" data-app-plugin="{escape(pid, quote=True)}" data-app-icon="{escape(icon_name, quote=True)}" data-app-intro-pending="{str(intro_pending).lower()}"{navigation_data}{initial_state} aria-label="{escape(label, quote=True)}"{hint}>{svg}<span class="app-bar-label" data-label="{escape(label, quote=True)}"><span>{escape(label)}</span></span>{badge}</button>'
            if target == "plugin_library":
                apps.append(
                    f'<div class="app-bar-entry app-bar-entry-action" data-app-entry="{escape(target, quote=True)}" data-app-plugin="{escape(pid, quote=True)}" data-app-persist-plugin="false" draggable="true">'
                    f'{button}<button type="button" class="app-bar-action" data-library-pick data-app-route="{escape(target, quote=True)}" aria-label="Select media for a collection" title="Select media for a collection">{icon("plus")}</button></div>'
                )
            elif pid == "plugin_manager":
                enable_available = bool(enableable_plugin_ids - enabled)
                disable_available = bool(local_plugin_ids & enabled)
                preferred_mode = getattr(plugin_manager, "sidebar_action_mode", None)
                if preferred_mode == "enable" and enable_available:
                    mode = "enable"
                elif preferred_mode == "disable" and disable_available:
                    mode = "disable"
                else:
                    mode = "enable" if enable_available or not disable_available else "disable"
                action_label = "Enable one local app or plugin" if mode == "enable" else "Disable one local app or plugin"
                action_icon = "plus" if mode == "enable" else "minus"
                manager_entry = (
                    f'<div class="app-bar-entry app-bar-entry-action app-bar-manager" data-app-entry="{escape(target, quote=True)}">'
                    f'{button}<button type="button" class="app-bar-action" data-app-manager-mode="{mode}" data-app-route="{escape(target, quote=True)}" aria-label="{action_label}" title="{action_label}">{icon(action_icon)}</button></div>'
                )
            elif pid == "configuration":
                bottom_entries.append(button)
            elif pid == "guides":
                bottom_entries.append(button)
            elif target == "plugin_library_trash":
                trash_entry = button
            else:
                persist_plugin = entry["plugin_tab"] and pid not in SYSTEM_PLUGINS
                apps.append(
                    f'<div class="app-bar-entry" data-app-entry="{escape(target, quote=True)}" '
                    f'data-app-plugin="{escape(pid, quote=True)}" '
                    f'data-app-persist-plugin="{str(persist_plugin).lower()}" draggable="true">{button}</div>'
                )
        manager = self.app.plugin_manager.plugins["plugin_manager"]
        intros = manager.information_cards_html()
        removed = [
            entry["id"] for entry in self.entries
            if entry["plugin"] not in SYSTEM_PLUGINS
            and entry["plugin"] not in enabled
            and (entry["plugin_tab"] or entry["plugin"] in local_plugin_ids)
        ]
        return self.stylesheet() + f'''<nav class="app-bar" aria-label="WanGP Apps" data-removed-apps="{escape(json.dumps(removed), quote=True)}">
            <div class="app-bar-brandrow"><button type="button" class="app-bar-brand" data-app-reload title="Reload WanGP and open the Library"><span class="app-bar-brand-full">WanGP</span><span class="app-bar-brand-short">GP</span></button><button type="button" class="app-bar-collapse" aria-label="Collapse sidebar" title="Collapse sidebar">{icon("collapse")}</button></div>
            <div class="app-bar-viewport"><wangp-app-links class="app-bar-apps">{''.join(apps)}</wangp-app-links></div>
            <div class="app-bar-overflow" hidden><button type="button" class="app-bar-more" aria-label="More Apps" title="More Apps" aria-expanded="false">{icon('more')}</button><div class="app-bar-menu" hidden>{''.join(apps)}</div></div>
            <div class="app-bar-bottom">{manager_entry or ""}<div class="app-bar-grid">{''.join(bottom_entries)}<button type="button" class="app-bar-mode" data-theme-toggle aria-label="Toggle color mode" title="Toggle color mode">{icon("moon", "theme-moon")}{icon("sun", "theme-sun")}<span class="app-bar-label" data-label="Theme"><span>Theme</span></span></button>{trash_entry or ""}</div></div>
            </nav>
            <div class="wangp-addon-route-status" role="status" hidden></div>
            <div class="app-welcome-backdrop" hidden><section class="app-welcome" role="dialog" aria-modal="true" aria-label="Plugin Details"><button type="button" class="app-welcome-close" aria-label="Close Introduction" title="Close">&times;</button>{intros}</section></div>'''
