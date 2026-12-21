from extractor.field_map import FIELD_MAP, BOX_20_CODES, SECTIONS_ORDER
from extractor.field_extractor import find_label_position
from tests.conftest import make_word

REQUIRED_KEYS = [
    "partnership_name", "partnership_ein",
    "partner_name", "partner_ein", "partner_type",
    "box_1", "box_2", "box_3",
    "box_4a", "box_4b", "box_4c",
    "box_5", "box_6a", "box_6b", "box_6c", "box_7",
    "box_8", "box_9a", "box_9b", "box_9c", "box_10",
    "box_11", "box_12", "box_13", "box_14", "box_15",
    "box_16", "box_17", "box_18", "box_19", "box_20",
    "capital_beginning", "capital_contributions", "capital_net_income",
    "capital_other", "capital_withdrawals", "capital_ending",
    "liability_nonrecourse", "liability_qualified_nonrecourse", "liability_recourse",
]

def test_all_required_fields_present():
    for key in REQUIRED_KEYS:
        assert key in FIELD_MAP, f"Missing field: {key}"

def test_field_entries_have_required_keys():
    for key, entry in FIELD_MAP.items():
        assert "label" in entry, f"{key} missing 'label'"
        assert "section" in entry, f"{key} missing 'section'"
        assert "search_direction" in entry, f"{key} missing 'search_direction'"
        assert entry["search_direction"] in ("right", "below"), \
            f"{key} has invalid direction: {entry['search_direction']}"

def test_multi_code_fields_flagged():
    for key in ["box_11", "box_13", "box_14", "box_15", "box_17", "box_18", "box_19", "box_20"]:
        assert FIELD_MAP[key].get("multi_code") is True, f"{key} should be multi_code"

def test_box_20_codes_has_common_codes():
    for code in ["Z", "AH", "A", "B"]:
        assert code in BOX_20_CODES, f"BOX_20_CODES missing code {code}"

def test_sections_order_covers_all_sections():
    sections_in_map = {e["section"] for e in FIELD_MAP.values()}
    for section in sections_in_map:
        assert section in SECTIONS_ORDER, f"Section '{section}' not in SECTIONS_ORDER"


def test_entity_type_field_maps_to_item_i1_not_item_h():
    """The general/limited partner question (Item G on the 2025 form, Item H on
    the older layout our synthetic fixtures use) and Item I1 ('What type of
    entity is this partner?') are different questions on the K-1. partner_type
    keeps the old Item H label as a legacy fallback; a separate entity_type
    field must read I1 -- neither field's labels may match the other's text."""
    assert "entity_type" in FIELD_MAP
    assert FIELD_MAP["entity_type"]["label"] != FIELD_MAP["partner_type"]["label"]
    assert "I1" in FIELD_MAP["entity_type"]["label"]
    assert FIELD_MAP["partner_type"]["label"].startswith("G ")
    legacy_h_label = next(
        lbl for lbl in FIELD_MAP["partner_type"]["legacy_labels"] if lbl.startswith("H ")
    )

    h_words = [
        make_word("H", 36, 300), make_word("General", 50, 300), make_word("partner", 110, 300),
        make_word("or", 165, 300), make_word("LLC", 185, 300),
    ]
    i1_words = [
        make_word("I1", 36, 330), make_word("What", 55, 330), make_word("type", 95, 330),
        make_word("of", 130, 330), make_word("entity", 150, 330), make_word("is", 195, 330),
        make_word("this", 215, 330), make_word("partner", 245, 330),
    ]

    # Item H's words must not satisfy Item I1's label match, and vice versa --
    # this is exactly the bug: before the fix, "partner_type" pointed at H's
    # text so it could never distinguish an I1-only page from an H-only page.
    assert find_label_position(h_words, legacy_h_label) is not None
    assert find_label_position(h_words, FIELD_MAP["entity_type"]["label"]) is None
    assert find_label_position(i1_words, FIELD_MAP["entity_type"]["label"]) is not None
    assert find_label_position(i1_words, FIELD_MAP["partner_type"]["label"]) is None
    assert find_label_position(i1_words, legacy_h_label) is None
