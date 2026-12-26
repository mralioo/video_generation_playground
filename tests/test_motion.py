"""The camera: soft, never outside the picture, never a jump. No ffmpeg needed."""
import pytest
from studio_core import motion
from studio_core.domain import MOTIONS


@pytest.mark.parametrize("kind", MOTIONS)
@pytest.mark.parametrize("focus", [None, (0.1, 0.2), (0.95, 0.9)])
@pytest.mark.parametrize("amount", [0.0, 0.5, 1.0, 2.0])
def test_the_camera_stays_in_the_picture_and_never_jumps(kind, focus, amount):
    seen = [motion.view(kind, p / 150, amount, focus) for p in range(151)]
    for zoom, x, y in seen:
        half = 0.5 / zoom
        assert 1 <= zoom <= motion.largest(kind, amount) + 1e-9
        assert half - 1e-9 <= x <= 1 - half + 1e-9 and half - 1e-9 <= y <= 1 - half + 1e-9
    for part in range(3):
        steps = [b[part] - a[part] for a, b in zip(seen, seen[1:])]
        assert max(map(abs, steps)) < 0.01
        assert max(abs(b - a) for a, b in zip(steps, steps[1:])) < 4e-4       # no sudden change of speed


def test_ease_begins_and_ends_at_rest():
    assert motion.ease(0) == 0 and motion.ease(1) == 1 and motion.ease(0.5) == pytest.approx(0.5)
    assert motion.ease(0.01) < 0.001 and all(motion.ease(p / 99) <= motion.ease((p + 1) / 99) for p in range(99))


def test_the_camera_goes_to_the_face():
    assert motion.view("zoom_in", 1, 1, (0.4, 0.45))[1:] == pytest.approx((0.5 / 1.18, 0.45))
    assert motion.view("zoom_in", 0, 1, (0.2, 0.2)) == (1, 0.5, 0.5)
    assert motion.view("zoom_out", 0, 1, (0.45, 0.5))[1] == pytest.approx(0.45) and motion.view("zoom_out", 1, 1, (0.45, 0.5))[0] == 1


def test_a_crop_keeps_what_matters_and_tall_pictures_stay_whole():
    x, y, w, h = motion.crop_window(1000, 2000, 16 / 9, (0.5, 0.2))
    assert (x, w) == (0, 1000) and y <= 400 <= y + h and y >= 0
    assert motion.crop_window(4000, 1000, 1, (1, 0.5))[0] == 3000
    assert motion.shows_whole("auto", 1000, 1500, 16 / 9) and not motion.shows_whole("auto", 1500, 1000, 16 / 9)
    assert motion.shows_whole("whole", 1600, 900, 16 / 9) and not motion.shows_whole("fill", 900, 1600, 16 / 9)
