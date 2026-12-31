"""Constants for Daybook."""
DOMAIN = "daybook"

CONF_CALENDARS = "calendars"
CONF_START_MODE = "start_mode"
CONF_START_OFFSET = "start_offset"
CONF_START_TIME = "start_time"
CONF_END_MODE = "end_mode"
CONF_END_OFFSET = "end_offset"
CONF_END_TIME = "end_time"
CONF_TV = "tv"
CONF_WEATHER = "weather"

START_BEFORE_FIRST = "before_first"
START_FIXED = "fixed"
END_AFTER_LAST = "after_last"
END_FIXED = "fixed"

DEFAULTS = {
    CONF_START_MODE: START_BEFORE_FIRST,
    CONF_START_OFFSET: 30,
    CONF_START_TIME: "08:00:00",
    CONF_END_MODE: END_AFTER_LAST,
    CONF_END_OFFSET: 0,
    CONF_END_TIME: "17:00:00",
}

EVENTS_REFRESH_MINUTES = 5
LOOKAHEAD_DAYS = 14
IMAGE_NAME = "daybook.jpg"
