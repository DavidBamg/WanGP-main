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
    assert 'class="wangp-library-play-badge"' in card
    assert 'class="wangp-library-type"' in card


def test_non_video_card_has_kind_icon_without_video_play_badge():
    card = MediaLibraryPlugin._media_card(_media("image"))

    assert 'data-kind="image"' in card
    assert 'class="wangp-library-type"' in card
    assert 'class="wangp-library-play-badge"' not in card
