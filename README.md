# Daybook for Frame of Mind

Today's meetings, drawn over the painting on a Samsung **The Frame** in Art Mode.

Daybook takes the painting [Frame of Mind](https://github.com/fjwillemsen/ha_frame_of_mind) is showing, blurs a soft band down the right side, and sets your Now, Next and Later meetings in it. Colors come from the painting itself, and the band is only as dark as it needs to be for the text to read. It runs entirely on your Home Assistant, with no cloud and no AI.

## Needs

- [Samsung TV Smart](https://github.com/TheFab21/ha-samsungtv-smart) with Frame Art support (`art_upload`, `art_select_image`, `art_delete`)
- [Frame of Mind](https://github.com/fjwillemsen/ha_frame_of_mind)
- Any Home Assistant calendar (Google, Outlook, CalDAV, iCloud, ICS…)
- Optional: a weather entity

## Install

HACS → three dots → **Custom repositories** → add this repo as an *Integration* → install **Daybook for Frame of Mind** → restart → **Settings → Devices & services → Add integration → Daybook**.

## Settings

| Setting | What it does |
|---|---|
| Calendars | One or more calendars to read. All-day events are skipped. |
| Show the agenda | **Before the first meeting** (default 30 min) or **at a set time**. Never before Frame of Mind's daily change, so it always sits on that day's painting. |
| Hide the agenda | **After the last meeting** (default 0 min) or **at a set time**. The plain painting comes back and Daybook's image is deleted. |
| Frame TV, Weather (options) | Found automatically; override if you have more than one. |

## Entities

- `switch.daybook_show_agenda`: turn it off to keep the plain painting.
- `sensor.daybook_status`: showing, waiting, done for today, TV off… with band strength and contrast as attributes.
- `image.daybook_preview`: the last board drawn.
- `button.daybook_redraw_now`

## How it behaves

- Checks the calendar every 5 minutes and on any calendar change. Checks the board every minute and redraws only when the text, weather or painting changed.
- Waits while the TV is off or out of Art Mode.
- Draws over a new painting as soon as Frame of Mind says it is on the TV (its `frame_of_mind_artwork_displayed` event, Frame of Mind 0.4.1 or newer). With older versions it waits a minute after the painting changes.
- Saves the board in Home Assistant's private storage folder (`.storage/daybook/`), not in the Media browser or on the web.
- Keeps exactly one Daybook image on the TV. Each new one replaces and deletes the last, and Frame of Mind's images are never touched.

## The rules

All in `custom_components/daybook/render.py`, and checked by `tests/test_rules.py`:

- **Colors:** band tint from the painting's darkest palette color, text from its lightest, each pushed darker or lighter until it can do its job.
- **Contrast:** the band darkens just enough for 4.5:1 on titles and 3.5:1 on times and labels, measured against the brightest 5% of the art behind the text.
- **Type:** Fraunces for the date and titles, Figtree for times, labels and weather, with a thin shadow down and to the right.
- **Layout:** right aligned, 36 px margins (on a 1920 board), titles wrap to two lines and cut on whole words, Later shows three rows or two plus "+N more", and the band is sized to the widest line.

Run `python -m pytest tests`. Add your own paintings to `tests/paintings/` as `name.jpg` plus `name.txt` holding its palette hex colors.

## Fonts and icons

Fraunces and Figtree, SIL Open Font License 1.1 (see `custom_components/daybook/fonts/`). Weather icons are [Meteocons](https://meteocons.com) by Bas Milius, line style, MIT (see `custom_components/daybook/icons/`), picked from the weather condition and whether the sun is up.
