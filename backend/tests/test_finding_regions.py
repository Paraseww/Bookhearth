"""Region spots: one spot for a jumbled area (several layout spots close together, or a disordered script)."""
from app.services.finding import DETECTORS, find_all
from app.services.finding.regions import REGION_MAX, find, group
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
    "ANNA: And you? TOM: I slept.\n\n"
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
    assert SCRIPT_ACROSS[s["start"]:s["end"]].endswith("TOM: I slept.")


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


def test_mid_line_caps_label_needs_the_name_at_a_line_start():
    text = ("Smith: Slowly, as always.\n\nJones: Not at all. NOTE: this was 1990.\n\n"
            "Smith: They phoned the BBC: they called twice.\n\nJones: Fine.")
    assert find(text, {}) == []


def test_common_label_words_are_not_speakers():
    text = "Note: one.\n\nTip: two.\n\nNote: three.\n\nNote:\n\nTip: four."
    assert find(text, {}) == []


def test_long_chain_of_close_spots_is_split_into_capped_regions():
    chain = [_layout(i * 350, i * 350 + 10) for i in range(20)]
    regions = [s for s in group(chain) if s["reason"].startswith("region:")]
    assert len(regions) >= 2
    assert all(s["end"] - s["start"] <= REGION_MAX for s in regions)
    covered = sum(len(s["parts"]) for s in regions) + len([s for s in group(chain) if not s["reason"].startswith("region:")])
    assert covered == 20


def test_region_keeps_its_member_spots_as_parts():
    (region,) = group([_layout(10, 20), _layout(100, 110), _layout(300, 320)])
    assert [(p["start"], p["end"], p["reason"]) for p in region["parts"]] == [
        (10, 20, "split_paragraph: x"), (100, 110, "split_paragraph: x"), (300, 320, "split_paragraph: x")]


def test_merged_and_absorbing_regions_stay_capped():
    script = spot(0, 1200, LAYOUT, "regions", "region: speaker lines out of order")
    cluster = [_layout(1100, 1110), _layout(1400, 1410), _layout(1700, 1710), _layout(2000, 2010),
               _layout(2300, 2310), _layout(2600, 2700)]
    out = group([script, *cluster])
    regions = [s for s in out if s["reason"].startswith("region:")]
    assert all(s["end"] - s["start"] <= REGION_MAX for s in regions)
    covered = {(p["start"], p["end"]) for s in regions for p in s["parts"]}
    loose = {(s["start"], s["end"]) for s in out if not s["reason"].startswith("region:")}
    assert {(s["start"], s["end"]) for s in cluster} <= covered | loose


def test_overlapping_regions_that_cannot_merge_do_not_overlap():
    first = spot(0, 1200, LAYOUT, "regions", "region: speaker lines out of order")
    second = spot(1000, 2000, LAYOUT, "regions", "region: speaker labels parted from their lines")
    out = sorted(group([first, second]), key=lambda s: s["start"])
    assert [(s["start"], s["end"]) for s in out] == [(0, 1200), (1200, 2000)]
