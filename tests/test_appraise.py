"""Auto Appraisal: reading the result notification (texts as an OCR reads them off the
recording: the 'Appraised' line shows the fish as it was, the new mutation is in the
'Mutation Changed' line)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deepfish.appraise import find_target, latest_block, new_mutation  # noqa: E402


def test_new_mutation_from_the_changed_line():
    b = latest_block(["LIL_M", "Appraised Shiny Sparkling Moonstone (x11)", "Weight Appraised ↑ 1.3kg",
                      "Mutation Changed + Frozen", "-368 C$"])
    assert new_mutation(b) == "Frozen"
    assert find_target(b, ["Frozen"]) == "Frozen"
    assert find_target(b, ["Darkened", "Shiny"]) is None


def test_old_mutation_in_the_name_does_not_count():
    b = latest_block(["Appraised Shiny Sparkling Decayed Moonstone", "Weight Appraised + 4kg", "Mutation Removed v"])
    assert new_mutation(b) == ""
    assert find_target(b, ["Decayed"]) is None


def test_weight_only_and_ocr_typos():
    b = latest_block(["Appraised Shiny Sparkling Big Moonstone (x10)", "Weight Depressed v 2.8kg"])
    assert find_target(b, ["Big", "Frozen"]) is None
    b = latest_block(["Apprajsed Shiny Sparklinq Moonstone", "Mutatlon Changed t Darkenad"])
    assert find_target(b, ["Darkened"]) == "Darkened"
    b = latest_block(["Appraised Moonstone", "Mutation Changed ↑ Jack-o'"])
    assert find_target(b, ["Jack-o'"]) == "Jack-o'"


def test_only_the_newest_notification():
    lines = ["Appraised Shiny Sparkling Moonstone", "Weight Appraised ↑ 1kg",
             "Appraised Shiny Sparkling Moonstone", "Mutation Changed ↑ Frozen"]
    assert find_target(latest_block(lines), ["Frozen"]) is None
