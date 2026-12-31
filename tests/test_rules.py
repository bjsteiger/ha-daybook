"""The band must stay readable on any painting, and the schedule must follow the settings.

Run: python -m pytest tests
Drop extra .jpg paintings into tests/paintings/ (with a same-named .txt of hex colors) to test them too.
"""
from datetime import datetime, timedelta
from pathlib import Path
import sys

import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parents[1] / "custom_components" / "daybook"))
import render as R  # noqa: E402
import schedule as Sch  # noqa: E402

BUSY = R.Board(
    "Wednesday", "December 30", "38°  Cloudy · H 41° L 27°",
    R.Item("Quarterly business review with the EMEA partner leadership team and finance", "1:30 to 2:45"),
    R.Item("Brand refresh creative review, round two with agency", "3:00 to 4:00"), "Next",
    [("4:00", "Candidate interview, Senior Product Marketing Manager"), ("4:30", "Weekly 1:1"),
     ("5:00", "Budget sync"), ("5:30", "Board deck prep"), ("6:00", "APAC standup")], "partly-cloudy-day")


def _solid(c):
    return Image.new("RGB", (1920, 1080), c)


def _stripes():
    img = Image.new("RGB", (1920, 1080))
    d = ImageDraw.Draw(img)
    cs = ["#d62828", "#f7d02c", "#1f6fd1", "#ffffff", "#111111"]
    for i in range(40):
        d.rectangle([i * 48, 0, i * 48 + 48, 1080], fill=cs[i % 5])
    return img


def _bright_right():
    img = _solid("#2a2a2a")
    ImageDraw.Draw(img).rectangle([1300, 0, 1920, 1080], fill="#fffbe8")
    return img


CASES = {
    "near-white, no dark colors": (_solid("#f5f4ee"), ["#fbfaf6", "#f2f1ec", "#ecebe4", "#e4e2da"]),
    "near-black, no light colors": (_solid("#07080a"), ["#07080a", "#0c0d10", "#14161a", "#1b1d22"]),
    "saturated stripes": (_stripes(), ["#d62828", "#f7d02c", "#1f6fd1", "#ffffff", "#111111"]),
    "bright only behind text": (_bright_right(), ["#2a2a2a", "#3a3a3a", "#fffbe8", "#e8e2c8"]),
    "mid gray": (_solid("#808080"), ["#808080", "#707070", "#909090"]),
}
for jpg in sorted((Path(__file__).parent / "paintings").glob("*.jpg")):
    cols = jpg.with_suffix(".txt").read_text().split()
    CASES[jpg.stem] = (Image.open(jpg), cols)


@pytest.mark.parametrize("name", list(CASES))
def test_band_is_readable(name):
    img, cols = CASES[name]
    res = R.render(img, cols, BUSY)
    assert res.image.size == (3840, 2160)
    assert res.ink_contrast >= R.INK_MIN - 0.05, f"{name}: ink {res.ink_contrast}"
    assert res.muted_contrast >= R.MUTED_MIN - 0.05, f"{name}: muted {res.muted_contrast}"
    assert 0 <= res.scrim <= R.SCRIM_MAX + 0.02


def test_cutoffs_end_on_whole_words():
    f = R.Fonts()
    out = R._wrap(f.now, BUSY.now.title, R.MAX_W * R.S, 2, -0.78 * R.S)
    assert len(out) == 2 and out[-1].endswith("…")
    last = out[-1].rstrip("…").split()[-1].lower()
    assert last not in R.STOPWORDS
    assert out[-1].rstrip("…") and not out[-1].rstrip("…").endswith(" ")


DAY = datetime(2026, 12, 30, 0, 0)
EVENTS = [Sch.Event("Standup", DAY.replace(hour=9), DAY.replace(hour=9, minute=15)),
          Sch.Event("Review", DAY.replace(hour=13, minute=30), DAY.replace(hour=14, minute=45)),
          Sch.Event("Sync", DAY.replace(hour=15), DAY.replace(hour=16))]
OPTS = {"start_mode": "before_first", "start_offset": 30, "start_time": "08:00:00",
        "end_mode": "after_last", "end_offset": 0, "end_time": "17:00:00"}


def test_window_dynamic():
    w = Sch.window(EVENTS, DAY.replace(hour=10), OPTS, "05:30:00")
    assert w.start == DAY.replace(hour=8, minute=30) and w.end == DAY.replace(hour=16)
    assert not w.active(DAY.replace(hour=8)) and w.active(DAY.replace(hour=8, minute=30))
    assert not w.active(DAY.replace(hour=16))


def test_window_fixed_and_art_change():
    o = {**OPTS, "start_mode": "fixed", "start_time": "05:00:00", "end_mode": "fixed", "end_time": "17:00:00"}
    w = Sch.window(EVENTS, DAY.replace(hour=10), o, "05:30:00")
    assert w.start == DAY.replace(hour=5, minute=30)   # never before the daily painting change
    assert w.end == DAY.replace(hour=17)


def test_no_meetings_no_window():
    assert not Sch.window([], DAY.replace(hour=10), OPTS, None).active(DAY.replace(hour=10))


def test_board_states():
    b = Sch.board_for(EVENTS, DAY.replace(hour=13, minute=45), None)
    assert b.now.title == "Review" and b.now.when == "1:30 to 2:45"
    assert b.next.title == "Sync" and b.later == []
    b = Sch.board_for(EVENTS, DAY.replace(hour=11), None)
    assert b.now is None and b.next.title == "Review" and b.later == [("3:00", "Sync")]
    res = R.render(_solid("#808080"), ["#808080", "#707070", "#909090"], b)
    assert res.image.size == (3840, 2160)


def test_every_icon_is_bundled():
    import re
    src = (Path(R.__file__).parent / "engine.py").read_text()
    block = src.split("ICONS = {", 1)[1].split("}", 1)[0]
    names = set(re.findall(r'"([a-z-]+)"', block.split(":", 1)[1])) | {"not-available"}
    names -= {k for k in re.findall(r'"([a-z-]+)":', block)}
    for n in re.findall(r'\("([a-z-]+)", "([a-z-]+)"\)', block):
        names |= set(n)
    missing = [n for n in names if not (R.ICON_DIR / f"{n}.png").exists()]
    assert not missing, missing


def test_done_for_the_day():
    b = Sch.board_for(EVENTS, DAY.replace(hour=16, minute=5), None)
    assert b.now.title == "" and b.now.when == "" and b.now_label == "Nothing else today"
    assert b.next is None and b.later == []
    res = R.render(_solid("#808080"), ["#808080", "#707070", "#909090"], b)
    assert res.image.size == (3840, 2160)


def test_agenda_states():
    agenda, Event = Sch.agenda, Sch.Event
    d = datetime(2026, 12, 31, 0, 0)
    ev = [Event("Barber", d.replace(hour=9), d.replace(hour=9, minute=30)),
          Event("Hike", d.replace(hour=13), d.replace(hour=15)),
          Event("Call", d.replace(hour=16), d.replace(hour=16, minute=30))]
    a = agenda(ev, d.replace(hour=8))
    assert a["state"] == "free" and a["now"] is None
    assert a["next"]["title"] == "Barber" and a["next"]["when"] == "9:00 to 9:30"
    assert [x["title"] for x in a["later"]] == ["Hike", "Call"] and a["remaining"] == 3
    a = agenda(ev, d.replace(hour=9, minute=10))
    assert a["state"] == "in_meeting" and a["now"]["title"] == "Barber" and a["next"]["title"] == "Hike"
    a = agenda(ev, d.replace(hour=17))
    assert a["state"] == "done" and a["next"] is None and a["later"] == []
    assert agenda([], d)["state"] == "clear"


def test_agenda_next_day():
    agenda, Event = Sch.agenda, Sch.Event
    fri = datetime(2027, 1, 8, 0, 0)  # a Friday
    today = [Event("Wrap up", fri.replace(hour=15), fri.replace(hour=16))]
    mon = fri + timedelta(days=3)
    ahead = [Event("Standup", mon.replace(hour=9), mon.replace(hour=9, minute=15)),
             Event("Review", mon.replace(hour=11), mon.replace(hour=12)),
             Event("Later week", mon.replace(day=13, hour=10), mon.replace(day=13, hour=11))]
    a = agenda(today, fri.replace(hour=17), ahead)
    assert a["state"] == "done"
    assert a["next_day"]["label"] == "Monday, January 11" and a["next_day"]["date"] == "2027-01-11"
    assert [x["title"] for x in a["next_day"]["events"]] == ["Standup", "Review"]
    thu = fri - timedelta(days=1)
    b = agenda([], thu.replace(hour=18), [Event("Wrap up", fri.replace(hour=15), fri.replace(hour=16))])
    assert b["state"] == "clear" and b["next_day"]["label"] == "Tomorrow"
    assert agenda([], fri, [])["next_day"] is None


def test_clean_location():
    c = Sch.clean_location
    assert c("https://example.zoom.us/j/12345678901?pwd=FAKEpasscode123") == "Zoom"
    assert c("12 Main St\nSpringfield, PA, United States") == "12 Main St"
    assert c("Microsoft Teams Meeting https://teams.microsoft.com/l/meetup-join/19%3a") == "Microsoft Teams Meeting"
    assert c("Conference Room B; https://meet.google.com/abc-defg-hij") == "Conference Room B · Google Meet"
    assert c("https://example.com/room/42") == "Online"
    assert c("") == "" and c("Home") == "Home"
