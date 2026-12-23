"""PR 69: the English summary comes from the same call and gets «the same clean-up as the Greek».
`garbled()` decides that an answer is broken (and the next model is tried). Since PR 94 it reads summary_en
too (the gap of report 2026-11-17, §2.1, is closed).

PR 94 counts all the words together, so a clean English summary dilutes a broken Greek one: an answer that
is broken by itself must stay broken when a clean edition is added next to it (adding a gate must not
weaken the one there was). Report 2026-12-23, §2.1."""
import pytest

from elf import news

GREEK = "Ο Montero είναι σε φόρμα και παίζει απόψε απέναντι στη Fenerbahce με καλό πρόγραμμα. " * 3
BROKEN_EN = "Mοntero is in gοod fοrm and plays tοnight against Fenerbahce%x with a gοod schedule."  # Greek ο in Latin words


def test_the_broken_words_are_seen_as_broken():
    # the check itself: these words count as broken when they are in the Greek summary
    assert news.garbled({"summary_el": BROKEN_EN, "availability": [], "expert": []})


def test_a_broken_english_summary_makes_the_answer_broken():
    assert news.garbled({"summary_el": GREEK, "summary_en": BROKEN_EN, "availability": [], "expert": []})


def test_a_clean_english_summary_does_not():
    en = "Montero is in good form and plays tonight against Fenerbahce, 48% from three."
    assert not news.garbled({"summary_el": GREEK, "summary_en": en, "availability": [], "expert": []})


# 3 broken words in 103: over 2% and at least 3, so broken by itself (the rule in garbled()'s docstring)
BROKEN_EL = " ".join(["καλή"] * 100) + " καλόs επιστροͯdής Χαμηλ%"
CLEAN_EN = "Montero is in good form tonight. " * 20       # 120 clean words

DILUTED = pytest.mark.xfail(strict=True, reason="KNOWN BUG: garbled() pools the words of both summaries, "
                            "a clean English one hides a broken Greek one (report 2026-12-23, §2.1)")


def test_the_greek_summary_alone_is_broken():
    assert news.garbled({"summary_el": BROKEN_EL, "availability": [], "expert": []})


@DILUTED
def test_a_clean_english_summary_does_not_hide_a_broken_greek_one():
    assert news.garbled({"summary_el": BROKEN_EL, "summary_en": CLEAN_EN, "availability": [], "expert": []})


@DILUTED
def test_a_clean_greek_summary_does_not_hide_a_broken_english_one():
    broken_en = " ".join(["good"] * 100) + " gοod fοrm tοnight"   # Greek ο in 3 Latin words
    assert news.garbled({"summary_el": " ".join(["καλή"] * 120), "summary_en": broken_en,
                         "availability": [], "expert": []})
