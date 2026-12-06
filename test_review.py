from generator import DemoProvider, _parse_list


def test_parse_json_array():
    assert _parse_list('Ось: ["Текст без змісту", "Немає пропозиції"]') == ["Текст без змісту", "Немає пропозиції"]


def test_parse_empty_array():
    assert _parse_list("[]") == []


def test_parse_lines_fallback_capped_at_three():
    assert _parse_list("- a\n- b\n- c\n- d") == ["a", "b", "c"]


def test_similar_drops_the_original_and_caps_count():
    class Fake:
        _limit_line = staticmethod(lambda *a: "- headline: at most 30 characters")

        def _ask(self, prompt, max_tokens=0):
            return '["Свіжа кава щодня", "Кава в зернах", "Зерна з обсмажки", "Ще один"]'

    from generator import AnthropicProvider
    rules = {"platforms": {"google_ads": {"label": "Google Ads"}}}
    out = AnthropicProvider.similar(Fake(), "google_ads", "headline", "Кава в зернах", rules)
    assert out == ["Свіжа кава щодня", "Зерна з обсмажки"]


def test_demo_review_is_ok():
    assert DemoProvider().review("google_ads", "headline", "Кава", [], {}) == {"level": "ok", "notes": []}


def test_parse_review_levels():
    from generator import _parse_review
    assert _parse_review('{"level": "bad", "notes": ["Без сенсу"]}') == {"level": "bad", "notes": ["Без сенсу"]}
    assert _parse_review('```json\n{"level": "ok", "notes": []}\n```') == {"level": "ok", "notes": []}
    assert _parse_review('{"level": "???", "notes": ["x"]}')["level"] == "warn"
    assert _parse_review('{"level": "bad", "notes": []}')["notes"]  # never red without a reason shown
