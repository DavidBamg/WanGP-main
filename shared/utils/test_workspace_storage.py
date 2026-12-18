from pathlib import Path

from shared.utils.workspace_storage import OUTPUT_KEYS, normalize_output_paths


def test_legacy_default_outputs_move_to_library_type_folders(tmp_path):
    config = {
        "save_path": "outputs",
        "image_save_path": str(tmp_path / "outputs"),
        "audio_save_path": "outputs",
    }

    normalize_output_paths(config, tmp_path)

    assert [Path(config[key]) for key in OUTPUT_KEYS] == [
        (tmp_path / "library" / "videos").resolve(),
        (tmp_path / "library" / "images").resolve(),
        (tmp_path / "library" / "audio").resolve(),
        (tmp_path / "library" / "3d").resolve(),
    ]


def test_custom_output_paths_are_preserved(tmp_path):
    custom_video = tmp_path / "renders"
    custom_images = tmp_path / "stills"
    config = {"save_path": str(custom_video), "image_save_path": str(custom_images)}

    normalize_output_paths(config, tmp_path)

    assert config == {
        "save_path": str(custom_video),
        "image_save_path": str(custom_images),
        "audio_save_path": str(custom_video),
        "mesh_save_path": str(custom_video),
    }
