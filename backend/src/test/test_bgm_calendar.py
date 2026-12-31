"""Air weekday matching against the Bangumi.tv calendar (match_weekday)."""

from module.parser.analyser.bgm_calendar import match_weekday

CALENDAR = [
    {"name": "Sousou no Frieren", "name_cn": "葬送的芙莉莲", "air_weekday": 4},
    {"name": "Kusuriya no Hitorigoto", "name_cn": "药屋少女的呢喃", "air_weekday": 5},
]


def test_substring_match_still_works():
    assert match_weekday("葬送的芙莉莲 第二季", "", CALENDAR) == 4


def test_empty_titles_do_not_match_first_item():
    """With an empty title `"" in name_cn` is always true, which used to return the air
    day of the first bangumi in the calendar.
    """
    assert match_weekday("", "", CALENDAR) is None
    assert match_weekday("  ", "  ", CALENDAR) is None
