import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from plugins.plugin_manager.plugin import PluginManagerUIPlugin
from shared.gradio.app_bar import AppBar
from shared.utils.plugins import INSTALLED_REMOTE_PLUGINS_KEY, SYSTEM_PLUGINS


class PluginActionTests(unittest.TestCase):
    def setUp(self):
        self.plugin = PluginManagerUIPlugin()
        self.plugin.server_config = {
            "enabled_plugins": ["system_plugin", "bundled", "incompatible", "custom_edited"],
            INSTALLED_REMOTE_PLUGINS_KEY: ["remote_installed", "custom_edited"],
        }
        self.plugin.WanGP_version = "1.0"
        self.plugin.app = Mock()
        self.plugin.app.plugin_manager.get_plugins_info.return_value = [
            {"id": "system_plugin", "system": True, "uninstallable": False},
            {"id": "bundled", "uninstallable": False},
            {"id": "remote_installed", "uninstallable": True},
            {"id": "incompatible", "uninstallable": False, "wan2gp_version": "99.0"},
            {"id": "custom_edited", "uninstallable": True},
            {"id": "store_only", "uninstallable": True},
        ]
        self.plugin._write_server_config = Mock()
        self.plugin._build_plugins_html = Mock(return_value="enabled")
        self.plugin._build_available_plugins_html_outputs = Mock(return_value=["available"])

    def test_sidebar_actions_change_one_local_plugin_and_include_edited_plugins(self):
        self.assertEqual(
            self.plugin._get_local_plugin_ids(),
            {"bundled", "remote_installed", "incompatible", "custom_edited"},
        )
        self.assertEqual(
            self.plugin._get_local_plugin_ids(compatible_only=True),
            {"bundled", "remote_installed", "custom_edited"},
        )

        with patch("plugins.plugin_manager.plugin.gr.Info"), patch("plugins.plugin_manager.plugin.gr.Warning"):
            self.plugin._handle_plugin_action_from_json(json.dumps({"action": "enable_next_local"}))

        self.assertEqual(
            self.plugin.server_config["enabled_plugins"],
            ["system_plugin", "bundled", "incompatible", "custom_edited", "remote_installed"],
        )
        self.plugin._write_server_config.assert_called_once()
        self.assertTrue(self.plugin.restart_required)
        self.assertEqual(self.plugin.sidebar_action_mode, "disable")

        self.plugin._write_server_config.reset_mock()
        with patch("plugins.plugin_manager.plugin.gr.Info"), patch("plugins.plugin_manager.plugin.gr.Warning"):
            self.plugin._handle_plugin_action_from_json(json.dumps({"action": "disable_next_local"}))

        self.assertEqual(
            self.plugin.server_config["enabled_plugins"],
            ["system_plugin", "bundled", "incompatible", "custom_edited"],
        )
        self.plugin._write_server_config.assert_called_once()

        self.plugin._write_server_config.reset_mock()
        with patch("plugins.plugin_manager.plugin.gr.Info"), patch("plugins.plugin_manager.plugin.gr.Warning"):
            self.plugin._handle_plugin_action_from_json(json.dumps({"action": "disable_next_local"}))

        self.assertEqual(
            self.plugin.server_config["enabled_plugins"],
            ["system_plugin", "bundled", "incompatible"],
        )
        self.plugin._write_server_config.assert_called_once()
        self.assertEqual(self.plugin.sidebar_action_mode, "disable")

    def test_disabled_edited_plugin_is_removed_from_sidebar_markup(self):
        manager = Mock()
        manager._get_local_plugin_ids.return_value = {"custom_edited"}
        manager.information_cards_html.return_value = ""
        app_bar = object.__new__(AppBar)
        app_bar.app = SimpleNamespace(plugin_manager=SimpleNamespace(plugins={"plugin_manager": manager}))
        app_bar.config = {"enabled_plugins": list(SYSTEM_PLUGINS)}
        app_bar.tabs = SimpleNamespace(selected="plugin_library")
        app_bar.entries = [
            {"id": "plugin_library", "label": "Library", "plugin": "plugin_library", "plugin_tab": True, "icon": "library", "navigation": None, "panel": "", "visible": True},
            {"id": "plugin_custom_edited", "label": "Edited App", "plugin": "custom_edited", "plugin_tab": True, "icon": "apps", "navigation": None, "panel": "", "visible": True},
            {"id": "plugin_manager_tab", "label": "Apps & Plugin", "plugin": "plugin_manager", "plugin_tab": True, "icon": "apps", "navigation": None, "panel": "", "visible": True},
        ]

        markup = app_bar.render()

        self.assertNotIn('data-app-route="plugin_custom_edited"', markup)
        self.assertIn("plugin_custom_edited", markup.split('data-removed-apps="', 1)[1].split('"', 1)[0])


if __name__ == "__main__":
    unittest.main()
