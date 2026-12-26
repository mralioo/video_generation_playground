"""One style for a whole film: rules only."""
import pytest
from conftest import service
from studio_core.domain import MOTIONS, TRANSITIONS, Asset, AudioClip, OverlayClip, Project, Transition, VideoClip, video_starts

rules = service("studio-api", "app.domain.arrange")


def film(n=12, **meta):
    p = Project()
    for i in range(n):
        p.assets.append(Asset(id=f"as_{i}", kind="image", name=f"{i}", path=f"assets/{i}.jpg", meta={"signature": [i * 90 % 255] * 48, "light": 0.5, **meta}))
        p.timeline.video.append(VideoClip(id=f"vc_{i}", asset_id=f"as_{i}", duration=4, transition=Transition(type="fade", duration=0.5) if i else Transition()))
    return p


@pytest.mark.parametrize("look", rules.LOOKS)
def test_every_style_gives_a_film_the_renderer_knows(look):
    k, p = rules.LOOKS[look], film()
    before = p.model_dump()
    tl, _ = rules.arrange(p, look)
    assert p.model_dump() == before and [c.id for c in tl.video] == [c.id for c in p.timeline.video]
    assert {c.motion for c in tl.video} <= set(MOTIONS) and {c.transition.type for c in tl.video} <= set(TRANSITIONS)
    assert set(k["alike"] + k["other"] + [k["dark"]]) <= set(TRANSITIONS) and set(k["moves"] + k["people"]) <= set(MOTIONS)
    assert tl.video[0].transition.type == "cut" and all(c.transition.duration <= min(a.duration, c.duration) * 0.45 + 0.01 for a, c in zip(tl.video, tl.video[1:]))


def test_pictures_that_look_alike_melt_and_faces_are_never_panned_away():
    p = film(6, faces=1, focus=[0.4, 0.3])
    for a in p.assets:
        a.meta["signature"] = [100] * 48
    tl, _ = rules.arrange(p, "cinematic")
    assert {c.transition.type for c in tl.video[1:]} == {"fade"}
    assert not {c.motion for c in rules.arrange(p, "lively")[0].video} & {"pan_left", "pan_right"}


def test_only_the_chosen_shots_change():
    p = film()
    tl, _ = rules.arrange(p, "lively", ids=["vc_3"])
    assert [a.id for a, b in zip(tl.video, p.timeline.video) if a != b] == ["vc_3"]


def test_the_middle_of_each_change_lies_on_a_beat():
    p = film(10)
    beats = [round(0.2 + i * 0.5, 3) for i in range(200)]
    p.assets.append(Asset(id="as_m", kind="audio", name="m", path="assets/m.mp3", duration=100, meta={"beats": beats, "bpm": 120}))
    p.timeline.music.append(AudioClip(asset_id="as_m", start=1.0, trim_in=2.0))
    tl, notes = rules.arrange(p, "lively", beats=True)
    heard = [b - 2 + 1 for b in beats]
    for s, c in list(zip(video_starts(tl), tl.video))[1:]:
        assert min(abs(s + c.transition.duration / 2 - b) for b in heard) < 0.02
    assert "120" in notes[0]
    assert "no clear beat" in rules.arrange(film(), "smooth", beats=True)[1][0]


def test_a_video_is_never_longer_than_it_is_and_does_not_get_a_camera():
    p = film(4)
    p.assets[1] = Asset(id="as_1", kind="video", name="v", path="assets/v.mp4", duration=2.0)
    p.timeline.video[1].duration = 2.0
    p.assets.append(Asset(id="as_m", kind="audio", name="m", path="m.mp3", meta={"beats": [i * 1.9 for i in range(40)]}))
    p.timeline.music.append(AudioClip(asset_id="as_m"))
    tl, _ = rules.arrange(p, "smooth", beats=True)
    assert tl.video[1].motion == "none" and tl.video[1].duration <= 2.0


def test_words_follow_their_picture():
    p = film(5)
    at = video_starts(p.timeline)[3]
    p.timeline.overlays = [OverlayClip(text="here", start=at + 0.6, duration=2.8), OverlayClip(text="badge", start=0, duration=500)]
    tl, _ = rules.arrange(p, "gentle")
    now = video_starts(tl)[3]
    assert tl.overlays[0].start == pytest.approx(now + 0.6) and tl.overlays[0].start + tl.overlays[0].duration < now + tl.video[3].duration
    assert tl.overlays[1].duration == 500
    order = p.timeline.model_copy(deep=True)
    order.video.insert(0, order.video.pop(3))
    rules.follow(p.timeline, order)
    assert order.overlays[0].start == pytest.approx(0.6)


def test_a_title_keeps_its_length_and_its_camera():
    p = film(4)
    p.timeline.video[0].note, p.timeline.video[0].motion, p.timeline.video[0].duration = "card", "zoom_in", 3.6
    tl, _ = rules.arrange(p, "lively")
    assert (tl.video[0].duration, tl.video[0].motion, tl.video[1].transition.type) == (3.6, "zoom_in", "fade") and tl.video[1].duration == 2.6
