"""Masked swearing, rude words, mixed alphabets, templates, broken text, clickbait, unrealistic promises."""
import pytest

from validator import autofix, load_rules, validate_field

RULES = load_rules()


def hits(text, platform="meta", field="primary_text"):
    return {i.rule: i.severity for i in validate_field(platform, field, text, RULES)}


@pytest.mark.parametrize("text", [
    "Кава х*й знає яка смачна", "cyka яка кава", "6ля, знижки", "х.у.й знає", "б л я ціни",
    "f**k prices", "п**да", "бл*дь", "х**ня", "sh1t deal",
])
def test_masked_profanity_is_an_error(text):
    assert hits(text)["profanity"] == "error"


@pytest.mark.parametrize("text", ["Купи попу", "Жопа болить? Крем", "Ти дебіл, якщо не купиш", "Лох не мамонт", "Ах ти ж срака"])
def test_rude_words_need_review(text):
    assert hits(text)["vulgar"] == "review"


def test_mixed_alphabet_word_is_caught_and_autofixed():
    assert hits("Свіжа кaвa зі знижкою")["mixed_script"] == "review"
    assert hits("Свіжа кaвa", "google_ads", "headline")["mixed_script"] == "error"
    assert autofix("meta", "primary_text", "Свіжа кaвa зі знижкою", RULES) == "Свіжа кава зі знижкою"


@pytest.mark.parametrize("text", ["Знижка на {товар} 20%", "Купи [назва] сьогодні", "Кава XXX зі знижкою", "Lorem ipsum dolor"])
def test_unfilled_template_is_a_warning(text):
    assert hits(text)["placeholder"] == "warn"


@pytest.mark.parametrize("text", ["Кава кава зі знижкою", "Знижка 20% (до неділі", "Свіжа кава для", "Акція «тільки тиждень"])
def test_broken_text_is_a_warning(text):
    assert hits(text)["broken_text"] == "warn"


@pytest.mark.parametrize("text", ["ШОК! Ти не повіриш ціні", "Лікарі приховують цей засіб", "Один простий трюк для шкіри"])
def test_clickbait_needs_review(text):
    assert hits(text)["clickbait"] == "review"


@pytest.mark.parametrize("text", [
    "Схудни на 10 кг за тиждень", "Заробіток від 1000$ на день", "Знижка 150% на все",
    "Кредит без перевірок для всіх", "Пасивний дохід без ризику",
])
def test_unrealistic_promise_needs_review(text):
    assert hits(text)["unrealistic_promise"] == "review"


@pytest.mark.parametrize("text", [
    "Свіжа кава з доставкою", "Лохина свіжа, 1 кг", "Попадання в ціль: дартс", "Wi-Fi роутер TP-Link",
    "iPhone 15 чохол", "Крем під підгузок для немовлят", "Кава Aroma 1000 г", "Шоколад зі знижкою 20%",
    "Хочеш дізнатися більше? Пиши", "Посилання в профілі", "Тепла куртка: пух і вовна", "Ціна 5*5 см",
    "Знижка 50% на другу пару", "Даунтаун: квартири біля центру", "Трахея і бронхи: сироп від кашлю",
])
def test_normal_ads_stay_clean(text):
    new_rules = {"profanity", "vulgar", "mixed_script", "placeholder", "broken_text", "clickbait", "unrealistic_promise"}
    assert not new_rules & set(hits(text))
