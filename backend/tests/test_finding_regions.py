"""Region spots: one spot for a jumbled area (several layout spots close together, or a disordered script)."""
from app.services.finding import DETECTORS, find_all
from app.services.finding.regions import find, group
from app.services.finding.spots import LAYOUT, WORD, spot


def _layout(start, end):
    return spot(start, end, LAYOUT, "layout_rules", "split_paragraph: x")


def test_three_close_layout_spots_become_one_region():
    spots = [_layout(10, 20), _layout(100, 110), _layout(300, 320), spot(105, 108, WORD, "text_rules", "non_word: y")]
    out = group(spots)
    regions = [s for s in out if s["kind"] == LAYOUT]
    assert [(s["start"], s["end"], s["detector"]) for s in regions] == [(10, 320, "regions")]
    assert regions[0]["reason"].startswith("region: 3 layout spots")
    assert [(s["start"], s["kind"]) for s in out if s["kind"] == WORD] == [(105, WORD)]


def test_two_close_or_three_spread_spots_stay_as_they_are():
    two = [_layout(10, 20), _layout(100, 110)]
    spread = [_layout(10, 20), _layout(1000, 1010), _layout(2000, 2010)]
    assert group(two) == two
    assert group(spread) == spread


def test_layout_spots_inside_a_region_are_absorbed():
    region = spot(50, 400, LAYOUT, "regions", "region: speaker lines out of order")
    out = group([_layout(60, 70), region, _layout(390, 420)])
    assert [(s["start"], s["end"], s["detector"]) for s in out] == [(50, 420, "regions")]


SCRIPT_ACROSS = (
    "They acted it out.\n\n"
    "TOM: Where were you last night when the ANNA: I was at home reading\n\n"
    "lights went out? a book.\n\n"
    "TOM: Did you hear the storm? ANNA: Only the wind.\n\n"
    "The play ended there."
)
SCRIPT_GOOD = (
    "They acted it out.\n\n"
    "TOM: Where were you last night?\n\n"
    "ANNA: I was at home reading.\n\n"
    "TOM: Did you hear the storm?\n\n"
    "ANNA: Only the wind.\n\n"
    "The play ended there."
)


def test_script_read_across_two_columns_is_one_region():
    spots = find(SCRIPT_ACROSS, {})
    assert len(spots) == 1
    (s,) = spots
    assert s["kind"] == LAYOUT and s["detector"] == "regions" and s["reason"].startswith("region:")
    assert SCRIPT_ACROSS[s["start"]:s["end"]].startswith("TOM: Where")
    assert SCRIPT_ACROSS[s["start"]:s["end"]].endswith("Only the wind.")


def test_script_with_labels_parted_from_their_lines():
    text = "TOM:\n\nANNA:\n\nTOM:\n\nWhere were you?\n\nAt home.\n\nGood."
    (s,) = find(text, {})
    assert text[s["start"]:s["end"]].startswith("TOM:")


def test_one_speaker_many_times_in_a_row_is_a_region():
    text = ("TOM: Where were you?\n\nTOM: Did you hear?\n\nTOM: Why not?\n\n"
            "ANNA: At home.\n\nANNA: Only wind.\n\nANNA: I slept.")
    assert len(find(text, {})) == 1


def test_well_ordered_script_and_labelled_answers_are_kept():
    answers = ("Question one is hard.\n\nAnswer: Look at it again.\n\nQuestion two is easy.\n\n"
               "Answer: Read it twice.\n\nFor Men: Remember to ask.\n\nFor Women: Remember to tell.")
    assert find(SCRIPT_GOOD, {}) == []
    assert find(answers, {}) == []


def test_registered_and_applied_in_find_all():
    assert DETECTORS["regions"] is find
    spots = find_all(SCRIPT_ACROSS, {}, ["layout_rules", "regions"])
    assert [s["detector"] for s in spots if s["kind"] == LAYOUT] == ["regions"]


def test_a_dialogue_table_is_kept():
    table = ("| TOM: | Where were you? |\n|-|-|\n| ANNA: | At home. |\n| TOM: | Did you hear? |\n"
             "| ANNA: | Only wind. |")
    assert find(table, {}) == []
