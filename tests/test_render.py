"""What comes out, measured. Needs ffmpeg and OpenCV (they are in the media image): `make test`."""
import shutil
import subprocess

import pytest

cv2 = pytest.importorskip("cv2")
if not shutil.which("ffmpeg"):
    pytest.skip("no ffmpeg here", allow_module_level=True)
import numpy as np
from conftest import service
from studio_core import motion as camera
from studio_core import storage
from studio_core.domain import TRANSITIONS, Asset, AudioClip, LabOp, LabSession, OverlayClip, Project, Transition, VideoClip


@pytest.fixture
def media(data):
    return service("media", "app.render"), service("media", "app.look")


def project(clips, assets, **settings):
    p = Project(name="test", assets=assets)
    p.settings.fps = settings.pop("fps", 30)
    p.timeline.video = clips
    storage.ensure_project_dirs(p.id)
    return p


def picture(p, name, im):
    cv2.imwrite(str(storage.project_dir(p.id) / "assets" / name), im)


def dots(w=2400, h=1350, at=((0.3, 0.3), (0.5, 0.5), (0.72, 0.66))):
    im = np.full((h, w, 3), 20, np.uint8)
    for x, y in at:
        cv2.circle(im, (int(x * w), int(y * h)), 26, (255, 255, 255), -1, cv2.LINE_AA)
    return im


def read(path):
    cap, out = cv2.VideoCapture(str(path)), []
    while True:
        ok, f = cap.read()
        if not ok:
            return out
        out.append(f)


def track(frames, near):
    """The middle of one dot in every frame, in parts of a pixel."""
    x, y, way = *near, []
    for f in frames:
        g = f[..., 1].astype(np.float64)
        x0, y0 = int(max(0, x - 30)), int(max(0, y - 30))
        part = np.maximum(0, g[y0:y0 + 60, x0:x0 + 60] - 60)
        ys, xs = np.mgrid[y0:y0 + part.shape[0], x0:x0 + part.shape[1]]
        x, y = (part * xs).sum() / part.sum(), (part * ys).sum() / part.sum()
        way.append((x, y))
    return np.array(way)


def shake(way):
    """How much the speed changes from one frame to the next, in pixels: 0 is a perfect glide."""
    return float(np.abs(np.diff(way, 2, axis=0)).max())


@pytest.mark.parametrize("motion", ["zoom_in", "zoom_out", "drift_left", "pan_right", "zoom_in_left"])
def test_nothing_shakes(media, motion):
    render, _ = media
    p = project([VideoClip(asset_id="as_a", duration=5, motion=motion)], [Asset(id="as_a", kind="image", name="a", path="assets/a.png")])
    picture(p, "a.png", dots())
    seen = read(render.render(p, "draft"))
    assert len(seen) == 150 and seen[0].shape == (540, 960, 3)
    want = np.array([((0.5 - x) * z * 960 + 480, (0.5 - y) * z * 540 + 270) for z, x, y in (camera.view(motion, k / 150) for k in range(150))])
    got = track(seen, want[0])
    assert np.abs(got - want - (got - want).mean(axis=0)).max() < 0.3 and shake(got) < 0.3      # what is left is the compression of a draft; before, it was 1.4


def test_a_change_is_smooth_with_every_transition(media):
    render, _ = media
    assert set(service("media", "app.transitions").WAYS) == set(TRANSITIONS) - {"cut"}
    kinds = [t for t in TRANSITIONS if t != "cut"]
    clips = [VideoClip(asset_id=f"as_{i % 2}", duration=1.2, transition=Transition(type=k, duration=0.5) if i else Transition()) for i, k in enumerate(["cut", *kinds])]
    p = project(clips, [Asset(id=f"as_{i}", kind="image", name="a", path=f"assets/{i}.png") for i in range(2)])
    picture(p, "0.png", np.full((540, 960, 3), (40, 90, 200), np.uint8))
    picture(p, "1.png", np.full((540, 960, 3), (190, 120, 50), np.uint8))
    seen = read(render.render(p, "draft"))
    assert len(seen) == round((1.2 * len(clips) - 0.5 * len(kinds)) * 30)
    middle = [f[250:290, 460:500].mean(axis=(0, 1)) for f in seen]
    still = [i for i in range(1, len(clips)) if np.abs(middle[round((0.7 * i + 0.62) * 30)] - ((40, 90, 200) if i % 2 == 0 else (190, 120, 50))).max() > 6]
    assert not still, [kinds[i - 1] for i in still]       # each one ends at the new picture


def test_a_long_film_with_video_words_and_sound(media, data):
    render, look = media
    n = 60
    p = project([VideoClip(asset_id=f"as_{i}", duration=1.0, motion="zoom_in", transition=Transition(type="fade", duration=0.4) if i else Transition()) for i in range(n)], [], fps=24)
    folder = storage.project_dir(p.id) / "assets"
    for i in range(n):
        p.assets.append(Asset(id=f"as_{i}", kind="image", name="a", path=f"assets/{i}.jpg"))
        picture(p, f"{i}.jpg", np.full((300, 400, 3), i * 4, np.uint8))
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=320x240:r=25", str(folder / "v.mp4")], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=30", str(folder / "m.wav")], check=True)
    p.assets += [Asset(id="as_v", kind="video", name="v", path="assets/v.mp4", duration=1, width=320, height=240), Asset(id="as_m", kind="audio", name="m", path="assets/m.wav", duration=30)]
    p.timeline.video[5] = VideoClip(asset_id="as_v", duration=2, fit="auto", transition=Transition(type="blur", duration=0.4))
    p.timeline.video.append(VideoClip(asset_id=None, color="#abc", duration=1, grade="noir"))
    p.timeline.overlays = [OverlayClip(text="It's a “test”: 100%", start=1, duration=2)]
    p.timeline.music = [AudioClip(asset_id="as_m", volume=0.4)]
    said = []
    out = render.render(p, "draft", lambda f, m: said.append(f))
    info = storage.ffprobe(out)
    assert info["duration"] == pytest.approx(0.6 * n + 0.4 + 1 + 1, abs=0.1) and info["has_audio"] and said == sorted(said)


def test_colours_come_out_as_they_went_in(media):
    render, _ = media
    p = project([VideoClip(asset_id="as_a", duration=0.5)], [Asset(id="as_a", kind="image", name="a", path="assets/a.png")])
    picture(p, "a.png", np.full((540, 960, 3), (30, 60, 220), np.uint8))
    out = render.render(p, "draft")
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-frames:v", "1", "-vf", "scale=in_color_matrix=bt709,format=bgr24", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    assert np.abs(np.frombuffer(raw, np.uint8).reshape(-1, 3).mean(axis=0) - (30, 60, 220)).max() < 5


def test_a_missing_file_says_which_and_leaves_nothing(media):
    render, _ = media
    p = project([VideoClip(asset_id="as_a", duration=1)], [Asset(id="as_a", kind="image", name="the lake", path="assets/none.png")])
    with pytest.raises(Exception, match="the lake"):
        render.render(p, "draft")
    assert not list((storage.project_dir(p.id) / "renders").glob("*.mp4"))


def test_the_clip_lab_camera_does_not_shake_either(media):
    p = project([], [Asset(id="as_v", kind="video", name="v", path="assets/v.mp4", duration=4)])
    picture(p, "a.png", dots())
    folder = storage.project_dir(p.id) / "assets"
    subprocess.run(["ffmpeg", "-v", "error", "-loop", "1", "-t", "4", "-i", str(folder / "a.png"), "-r", "30", "-pix_fmt", "yuv420p", str(folder / "v.mp4")], check=True)
    lab = service("media", "app.lab_ops")
    rel, long = lab.apply_plan(p, LabSession(asset_id="as_v"), [LabOp(start=0, end=4, motion="zoom_in", freeze=0.5)])
    seen = read(storage.project_dir(p.id) / rel)
    assert long == 4.5 and len(seen) == 135 and shake(track(seen[:119], (960, 540))) < 0.25


def test_beats_are_found(media):
    _, look = media
    rate, bpm = look.RATE, 100
    wave = np.random.default_rng(1).normal(0, 0.01, rate * 40).astype(np.float32)
    for b in np.arange(0.5, 39, 60 / bpm):
        i = int(b * rate)
        wave[i:i + 2000] += np.sin(np.arange(2000) * 0.05) * np.exp(-np.arange(2000) / 400)
    got = look.beats(wave)
    assert got["bpm"] == pytest.approx(bpm, abs=2)
    late = [min(abs(b - x) for x in np.arange(0.5, 39, 60 / bpm)) for b in got["beats"][2:-2]]
    assert max(late) < 0.06
    assert look.beats(np.zeros(rate * 10, np.float32)) == {}


def test_what_is_learned_from_a_picture(media, data):
    from PIL import Image
    _, look = media
    exif = Image.Exif()
    exif[0x0132] = "2019:07:03 18:20:00"
    Image.new("RGB", (400, 300), (200, 200, 200)).save(data / "a.jpg", exif=exif)
    got = look.learn(data / "a.jpg", "image")
    assert got["taken_at"] == "2019-07-03T18:20:00" and got["light"] == pytest.approx(0.784, abs=0.01) and "focus" not in got and len(got["signature"]) == 48
    (data / "b.jpg").write_bytes(b"no picture")
    assert "look_error" in look.learn(data / "b.jpg", "image")
