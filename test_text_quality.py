"""Profanity and keyboard-mashing checks."""
import pytest

from validator import load_rules, validate_field

RULES = load_rules()
FIRST_FIELD = {p: next(iter(c["fields"])) for p, c in RULES["platforms"].items()}


def rules_hit(platform, text):
    return {i.rule: i for i in validate_field(platform, FIRST_FIELD[platform], text, RULES)}


@pytest.mark.parametrize("text", [
    "Купуй, сука, каву", "Охуєнна знижка", "Пиздець які ціни", "Заєбісь кава", "Бля, яка кава",
    "Ахуенный кофе", "Ебать какие скидки", "Fucking good coffee", "No bullshit pricing",
])
def test_profanity_is_caught(text):
    assert "profanity" in rules_hit("meta", text)


@pytest.mark.parametrize("text", [
    "Свіжий хліб щодня", "Святкова сукня зі знижкою", "Бляха для собаки з гравіюванням",
    "Кусок хлеба к обеду", "Потребуєте консультації? Пишіть", "Хутро та шуби", "Shiitake mushrooms",
    "Страхування авто онлайн", "Бджільництво для початківців", "CRM для бізнесу",
])
def test_normal_words_are_not_profanity_or_gibberish(text):
    hits = rules_hit("meta", text)
    assert "profanity" not in hits and "gibberish" not in hits


@pytest.mark.parametrize("text", ["пісясяфівфівфів", "фвпрнстк знижка", "ааааааа кава", "хахахахаха"])
def test_keyboard_mashing_needs_review(text):
    issue = rules_hit("google_ads", text)["gibberish"]
    assert issue.severity == "review"


def test_profanity_levels_follow_platform_policy():
    assert rules_hit("google_ads", "Купуй, сука")["profanity"].severity == "error"
    assert rules_hit("meta", "Купуй, сука")["profanity"].severity == "error"
    tiktok = rules_hit("tiktok", "Купуй, сука")["profanity"]
    assert tiktok.severity == "review" and tiktok.confidence == "unverified"
