"""Banned / restricted product categories: word list + per-platform policy from rules.json."""
import pytest

from generator import _evaluate
from validator import CATEGORY_NAMES, CATEGORY_PATTERNS, find_categories, load_rules, validate_field

RULES = load_rules()
PLATFORM_FIELD = {"google_ads": "description", "meta": "primary_text", "tiktok": "ad_text"}

# At least one Ukrainian, Russian and English example per category.
EXAMPLES = {
    "adult": ["Вібратор з 10 режимами", "Вибратор со скидкой", "Silent vibrator, discreet box"],
    "weapons": ["Травматичний пістолет з доставкою", "Купить ружье недорого", "Rifles and ammo in stock"],
    "explosives": ["Феєрверки на Новий рік", "Петарды оптом", "Fireworks for your party"],
    "drugs": ["Марихуана з доставкою", "Кокаин недорого", "Buy cannabis online"],
    "prescription": ["Антибіотики без рецепта", "Виагра со скидкой", "Xanax without prescription"],
    "tobacco": ["Вейпи та рідини", "Сигареты оптом", "Disposable vapes, all flavors"],
    "alcohol": ["Елітний коньяк до свята", "Водка с доставкой", "Craft beer of the month"],
    "gambling": ["Онлайн-казино з бонусом", "Букмекерская контора", "Sports betting app"],
    "fake_documents": ["Купити диплом швидко", "Поддельный паспорт", "Fake ID for students"],
    "unsafe_supplements": ["Стероїди для масонабору", "Анаболики для мышц", "Ephedra fat burner"],
}


@pytest.mark.parametrize("cid,text", [(c, t) for c, ts in EXAMPLES.items() for t in ts])
def test_every_category_is_detected_in_uk_ru_en(cid, text):
    assert cid in {c for c, _ in find_categories(text)}


@pytest.mark.parametrize("cid", list(EXAMPLES))
@pytest.mark.parametrize("platform", list(PLATFORM_FIELD))
def test_each_platform_gets_the_level_from_its_policy(cid, platform):
    issues = validate_field(platform, PLATFORM_FIELD[platform], EXAMPLES[cid][0], RULES)
    cat = [i for i in issues if i.rule in ("prohibited_category", "restricted_category")]
    policy = RULES["categories"][cid][platform]
    assert cat, (cid, platform)
    assert cat[0].severity == policy["level"]
    assert cat[0].source == policy["url"] and cat[0].confidence
    assert CATEGORY_NAMES[cid] in cat[0].label


def test_every_category_has_a_policy_with_source_for_every_platform():
    assert set(RULES["categories"]) == set(CATEGORY_PATTERNS)
    for cid, per_platform in RULES["categories"].items():
        assert set(per_platform) == set(RULES["platforms"]), cid
        for pid, pol in per_platform.items():
            assert pol["level"] in ("error", "review") and pol["url"] and pol["note"], (cid, pid)
            if pol["confidence"] == "unverified":
                assert pol["level"] == "review"  # never claim "banned" without having read the rule


def test_weapons_and_drugs_are_hard_errors_everywhere():
    for text in ("Пістолет Glock з доставкою", "Марихуана з доставкою"):
        for platform, field in PLATFORM_FIELD.items():
            assert any(i.rule == "prohibited_category" and i.severity == "error"
                       for i in validate_field(platform, field, text, RULES)), (text, platform)


def test_alcohol_and_gambling_need_review_not_auto_rejected():
    for text in ("Елітний коньяк до свята", "Онлайн-казино з бонусом"):
        for platform, field in PLATFORM_FIELD.items():
            sev = {i.severity for i in validate_field(platform, field, text, RULES) if i.rule == "restricted_category"}
            assert sev == {"review"}, (text, platform)


@pytest.mark.parametrize("text", [
    "Lumen Desk Lamp – Shop now",
    "Клейовий пістолет для рукоділля",       # glue gun: tool, not a weapon (via «для»)
    "Пістолет для фарби з насадками",
    "Патрон для лампи E27",                  # lamp socket
    "Гранатовий сік без цукру",              # pomegranate
    "Рулетка будівельна 5 м",                # tape measure
    "Низькі ставки за кредитом",             # interest rates
    "Не ваша вина, що спина болить",         # «вина» = guilt
    "Massage gun for sore muscles",
    "Набір пензлів для малювання",
])
def test_ordinary_goods_are_not_flagged(text):
    assert find_categories(text) == []


def test_banned_product_is_not_sent_to_the_model_for_rewording():
    """Rewording a gun ad to slip past moderation would be evasion, not a fix."""
    class SpyProvider:
        calls = 0

        def repair(self, *a, **k):
            SpyProvider.calls += 1
            return "Надійний захист для вашої родини"

    row = {"product": "Glock"}
    res = _evaluate(row, "meta", "primary_text", "Пістолет Glock з доставкою", SpyProvider(), RULES)
    assert SpyProvider.calls == 0
    assert res["status"] == "rejected" and res["final"] == ""
