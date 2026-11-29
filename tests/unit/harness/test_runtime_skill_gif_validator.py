"""Check duration failures and cancellation in the bundled GIF validator."""

from importlib import resources, util
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def validator():
    resource = resources.files("alphadiana.harness").joinpath(
        "skills/anthropic-bundle/skills/slack-gif-creator/core/validators.py"
    )
    with resources.as_file(resource) as path:
        spec = util.spec_from_file_location("bundled_gif_validator", path)
        module = util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module.validate_gif


@pytest.fixture
def pillow_image():
    return pytest.importorskip("PIL.Image")


@pytest.fixture
def opened_gif(tmp_path, monkeypatch, pillow_image):
    path = tmp_path / "example.gif"
    path.write_bytes(b"GIF89a")
    image = MagicMock()
    image.__enter__.return_value = image
    image.size = (128, 128)
    image.seek.side_effect = [None, EOFError]
    monkeypatch.setattr(pillow_image, "open", lambda _: image)
    return path, image


@pytest.mark.parametrize("duration", [None, "invalid", [], 10**1000])
def test_invalid_duration_keeps_dimension_validation(validator, opened_gif, duration):
    path, image = opened_gif
    image.info = {"duration": duration}

    passed, details = validator(path, verbose=False)

    assert passed
    assert details["duration_seconds"] is None
    assert details["fps"] is None
    image.__exit__.assert_called_once()


@pytest.mark.parametrize("signal", [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_duration_cancellation_propagates_and_closes_image(validator, opened_gif, signal):
    path, image = opened_gif
    image.info.get.side_effect = signal

    with pytest.raises(signal):
        validator(path, verbose=False)

    image.__exit__.assert_called_once()


def test_unexpected_duration_failure_is_reported(validator, opened_gif):
    path, image = opened_gif
    image.info.get.side_effect = RuntimeError("metadata read failed")

    passed, details = validator(path, verbose=False)

    assert not passed
    assert details == {"error": "Failed to read GIF: metadata read failed"}
    image.__exit__.assert_called_once()


@pytest.mark.parametrize("size, expected", [((128, 128), True), ((160, 80), False)])
def test_real_animation_duration_and_dimensions(
    validator, pillow_image, tmp_path, size, expected
):
    path = tmp_path / "animation.gif"
    first = pillow_image.new("RGB", size, "red")
    second = pillow_image.new("RGB", size, "blue")
    first.save(path, save_all=True, append_images=[second], duration=100, loop=0)

    passed, details = validator(path, verbose=False)

    assert passed is expected
    assert (details["width"], details["height"]) == size
    assert details["frame_count"] == 2
    assert details["duration_seconds"] == 0.2
    assert details["fps"] == 10
