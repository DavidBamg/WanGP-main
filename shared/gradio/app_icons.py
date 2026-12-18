# Copyright (c) 2026 DeepBeepMeep - part of WanGP, WanGP Community License 2.0 (see LICENSE.txt)
"""Small SVG marks shared by the app bar and the included-app cards."""
from html import escape

ICONS = {
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10h.01"/>',
    "expand": '<path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5"/>',
    "collapse": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16m9-11-3 3 3 3"/>',
    "back": '<path d="m10 5-7 7 7 7M3 12h18"/>',
    "link": '<path d="m10 13 4-4m-6 7-2 2a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0m4 0 2-2a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-6 0" transform="translate(1 -1)"/>',
    "media_gen": '<rect x="3" y="4" width="18" height="16" rx="2"/><path class="media-play" d="m10 8 6 4-6 4Z"/>',
    "edit": '<path d="m4 16 12-12 4 4L8 20H4Zm10-10 4 4"/>',
    "media_flow": '<path d="M4 12h12m0 0 5-5m-5 5 5 5"/><circle cx="4" cy="12" r="1.5"/><circle class="flow-point" cx="16" cy="12" r="1.5"/><circle class="flow-branch flow-branch-top" cx="21" cy="7" r="1.5"/><circle class="flow-branch flow-branch-bottom" cx="21" cy="17" r="1.5"/>',
    "showrunner": '<rect x="3" y="4" width="18" height="16" rx="2"/><path class="showrunner-line showrunner-line-1" d="M7 4v5"/><path class="showrunner-line showrunner-line-2" d="M12 4v5"/><path class="showrunner-line showrunner-line-3" d="M17 4v5"/><path class="showrunner-line showrunner-line-4" d="M3 12h18"/><path class="showrunner-line showrunner-line-5" d="M8 16h8"/>',
    "avatar": '<circle cx="12" cy="8" r="4"/><path class="avatar-male-hair" d="M8.2 6.7c.8-2.2 2.1-3.1 3.9-3.1 1.6 0 2.7.7 3.4 2"/><path class="avatar-female-hair" d="M7.8 9.5c-1-1.6-1.1-4.1.2-5.8C9 2.5 10.4 2 12 2s3 .5 4 1.7c1.3 1.7 1.2 4.2.2 5.8m-8.5-1v6.2m8.6-6.2v6.2"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "models_manager": '<path d="m12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5"/>',
    "video_mask_creator": '<path d="M4 4h16v16H4z"/><path d="M8 9h.01M16 9h.01M8 15c2.5 2 5.5 2 8 0"/>',
    "mask": '<circle cx="12" cy="12" r="9"/><g class="mask-eyes"><path d="M8 10h.01M16 10h.01"/></g><path class="mask-mouth mask-smile" d="M8 14c2.5 2.5 5.5 2.5 8 0"/><path class="mask-mouth mask-angry" d="m8 16 2-2 2 2 2-2 2 2"/><path class="mask-mouth mask-sad" d="M8 16c2.5-2.5 5.5-2.5 8 0"/>',
    "motion_designer": '<path d="M3 17c5 0 4-10 9-10h8"/><path class="motion-arrow" d="m16 3 4 4-4 4"/><circle cx="4" cy="17" r="2"/>',
    "configuration": '<path d="M4 7h10m4 0h2M4 17h2m4 0h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
    "settings": '<path d="m10 2-1 3-3 1-3-1-2 4 2 2v3l-2 2 2 4 3-1 3 1 1 3h4l1-3 3-1 3 1 2-4-2-2v-3l2-2-2-4-3 1-3-1-1-3Z"/><circle cx="12" cy="12" r="3"/>',
    "guides": '<path d="M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16Z"/><path class="info-mark" d="M9.7 9a2.4 2.4 0 1 1 4.1 1.7c-1.2 1.1-1.8 1.3-1.8 3M12 17h.01"/>',
    "app": '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 9h18M9 9v12M6 6h.01m3 0h.01"/>',
    "apps": '<rect class="apps-piece apps-piece-1" x="3" y="3" width="8" height="8" rx="1"/><rect class="apps-piece apps-piece-2" x="13" y="3" width="8" height="8" rx="1"/><rect class="apps-piece apps-piece-3" x="3" y="13" width="8" height="8" rx="1"/><rect class="apps-piece apps-piece-4" x="13" y="13" width="8" height="8" rx="1"/>',
    "library": '<rect class="library-piece library-piece-1" x="3" y="3" width="8" height="8" rx="1"/><rect class="library-piece library-piece-2" x="13" y="3" width="8" height="5" rx="1"/><rect class="library-piece library-piece-3" x="13" y="10" width="8" height="11" rx="1"/><rect class="library-piece library-piece-4" x="3" y="13" width="8" height="8" rx="1"/>',
    "lora": '<path d="M5 4h14v16H5z"/><path class="lora-line lora-line-1" d="M8 8h8"/><path class="lora-line lora-line-2" d="M8 12h8"/><path class="lora-line lora-line-3" d="M8 16h5"/>',
    "sample": '<path class="sample-scribble" d="M4 16c2-9 4 4 6-4s4 8 6-1 3 2 4-3"/><path class="sample-pencil" d="m17 6 3-3 2 2-3 3m-2-2 2 2"/>',
    "trash": '<path class="trash-lid" d="M4 7h16M9 7V4h6v3"/><path d="m6 7 1 13h10l1-13M10 11v5m4-5v5"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "filter": '<path d="M4 5h16M7 12h10m-7 7h4"/><circle cx="8" cy="5" r="1.5"/><circle cx="14" cy="12" r="1.5"/><circle cx="10" cy="19" r="1.5"/>',
    "minus": '<path d="M5 12h14"/>',
    "moon": '<path d="M20.5 15.5A8.5 8.5 0 0 1 8.5 3.5a8.6 8.6 0 1 0 12 12Z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/>',
    "more": '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    "play": '<path d="m9 6 9 6-9 6z"/>',
    "heart": '<path d="M20.8 8.8c0 5.2-8.8 10.1-8.8 10.1S3.2 14 3.2 8.8a4.2 4.2 0 0 1 7.6-2.5L12 8l1.2-1.7a4.2 4.2 0 0 1 7.6 2.5Z"/>',
    "reuse": '<path d="M20 7v5h-5"/><path d="M4.8 16a8 8 0 0 0 13.7 1.7L20 16M4 17v-5h5"/><path d="M19.2 8A8 8 0 0 0 5.5 6.3L4 8"/>',
    "image": '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9" r="1.5"/><path d="m21 15-5-5L5 20"/>',
    "audio": '<path d="M3 12h2l2-7 3 14 3-14 3 14 2-7h3"/>',
    "cube": '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="M3 8v9l9 5 9-5V8M12 13v9"/>',
    "world": '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m12 9 9 5-9 5-9-5 9-5Z"/><path d="M12 15v6"/>',
}


def icon(name, css_class=None):
    class_attribute = f' class="{escape(css_class, quote=True)}"' if css_class else ""
    return f'<svg{class_attribute} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS.get(name, ICONS["app"])}</svg>'
