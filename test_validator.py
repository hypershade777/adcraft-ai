import io

from generator import EXAMPLE_CSV, DemoProvider, _context, read_products, run_batch
from validator import autofix, has_errors, load_rules, validate_field, weighted_len

RULES = load_rules()


def rule_ids(platform, field, text):
    return {i.rule for i in validate_field(platform, field, text, RULES)}


def test_clean_google_headline_passes():
    assert validate_field("google_ads", "headline", "Lumen Desk Lamp – Shop now", RULES) == []


def test_google_headline_length_limit_is_30():
    assert "length_max" not in rule_ids("google_ads", "headline", "a" * 30)
    assert "length_max" in rule_ids("google_ads", "headline", "a" * 31)


def test_cjk_characters_count_double():
    assert weighted_len("日本語") == 6
    assert "length_max" in rule_ids("google_ads", "headline", "日" * 16)  # 32 weighted chars


def test_emoji_exclamation_and_repeats_are_errors():
    ids = rule_ids("google_ads", "headline", "🔥 Sale!!")
    assert {"no_emoji", "no_exclamation", "repeated_punct"} <= ids


def test_exclamation_is_allowed_in_google_description_but_not_doubled():
    assert "no_exclamation" not in rule_ids("google_ads", "description", "Great lamp! Order today.")
    assert "repeated_punct" in rule_ids("google_ads", "description", "Great lamp!! Order today.")


def test_phone_number_detected_but_prices_are_not():
    assert "phone_number" in rule_ids("google_ads", "description", "Call 555 123 4567 today")
    assert "phone_number" not in rule_ids("google_ads", "description", "From 1299 UAH, free delivery")


def test_symbol_substitution_and_dotted_letters():
    assert "symbol_substitution" in rule_ids("google_ads", "headline", "S@le today")
    assert "symbol_substitution" in rule_ids("tiktok", "ad_text", "F.L.O.W.E.R.S for you")


def test_meta_length_is_warning_before_error():
    sev = {i.rule: i.severity for i in validate_field("meta", "primary_text", "x" * 200, RULES)}
    assert sev["length_recommended"] == "warn"
    assert "length_max" not in sev


def test_meta_policy_flags_need_human_review():
    ids = rule_ids("meta", "primary_text", "Perfect for women over 40 – visible results in 14 days.")
    assert {"personal_attributes", "timeframe_promise"} <= ids
    assert "medical_claims" in rule_ids("meta", "headline", "This tea cures diabetes")


def test_ukrainian_medical_claim_detected():
    assert "medical_claims" in rule_ids("tiktok", "ad_text", "Цей чай лікує застуду")


def test_tiktok_brand_name_limits_and_emoji():
    assert "length_min" in rule_ids("tiktok", "brand_name", "A")
    assert "length_max" in rule_ids("tiktok", "brand_name", "A" * 21)
    assert "no_emoji" in rule_ids("tiktok", "brand_name", "Lumen 🔥")


def test_google_flags_timeframe_and_guarantee_claims():
    """Regression: 'results in 7 days, guaranteed' used to pass on Google Ads."""
    issues = validate_field("google_ads", "description", "Lumen Desk Lamp: results in 7 days, guaranteed", RULES)
    flagged = {i.rule: i.severity for i in issues}
    assert flagged["timeframe_promise"] == "review"
    assert flagged["comparative_claims"] == "review"
    assert not has_errors(issues)  # needs a human, but is not auto-rejected


def test_every_text_field_has_claim_checks():
    for pid, p in RULES["platforms"].items():
        for fname, f in p["fields"].items():
            if fname == "brand_name":
                continue
            ids = {c["id"] for c in f["checks"]}
            assert {"medical_claims", "timeframe_promise", "comparative_claims"} <= ids, (pid, fname)


def test_autofix_cleans_safe_problems_only():
    fixed = autofix("google_ads", "headline", "🔥 Lumen  Lamp!!", RULES)
    assert fixed == "Lumen Lamp."
    assert not has_errors(validate_field("google_ads", "headline", fixed, RULES))
    too_long = "This headline is far too long for the limit"
    assert autofix("google_ads", "headline", too_long, RULES) == too_long  # never truncated


def test_official_rules_carry_a_source_and_all_issues_have_labels():
    for i in validate_field("google_ads", "headline", "🔥 Sale!! Call 555 123 4567", RULES):
        assert i.source and i.confidence
        assert i.label and i.label != i.rule  # Ukrainian label present


def test_demo_pipeline_is_deterministic_and_catches_sloppy_copy():
    rows = read_products(io.StringIO(EXAMPLE_CSV))
    first = run_batch(rows, list(RULES["platforms"]), DemoProvider(), RULES)
    second = run_batch(rows, list(RULES["platforms"]), DemoProvider(), RULES)
    assert first == second
    statuses = {r["status"] for r in first}
    assert {"pass", "rejected"} <= statuses
    assert all(r["final"] == "" for r in first if r["status"] == "rejected")
    assert not any(has_errors(validate_field(r["platform"], r["field"], r["final"], RULES)) for r in first if r["final"])
    assert all("issue_list" in r for r in first)


def test_csv_saved_by_excel_in_windows_1251_is_read():
    raw = "product,usp,language\nЗелена Лавка,Свіжі овочі з ферми,uk\n".encode("cp1251")
    rows = read_products(io.BytesIO(raw))
    assert rows[0]["product"] == "Зелена Лавка"


def test_csv_with_semicolons_and_bom_is_read():
    raw = "product;usp;language\nЗелена Лавка;Свіжі овочі;uk\n".encode("utf-8-sig")
    assert read_products(io.BytesIO(raw))[0]["usp"] == "Свіжі овочі"


def test_csv_utf16_from_excel_unicode_text_is_read():
    raw = "product\tusp\nЗелена Лавка\tСвіжі овочі\n".encode("utf-16")
    assert read_products(io.BytesIO(raw))[0]["product"] == "Зелена Лавка"


def test_language_aliases_and_autodetect():
    assert _context({"product": "Лавка", "usp": "x", "language": "ua"})["lang"] == "uk"
    assert _context({"product": "Лавка", "usp": "Свіжі овочі"})["lang"] == "uk"  # no language column
    assert _context({"product": "Lamp", "usp": "Soft light"})["lang"] == "en"


def test_truncated_model_reply_keeps_the_complete_variants():
    """Regression: a thinking model got cut off mid-string and the whole generation failed."""
    from generator import _parse_variants

    cut = '{ "headline": [ "Бррратор - надійний вибір", "Різноманітні режими вібрації", "Купи'
    assert _parse_variants(cut, ["headline"]) == {"headline": ["Бррратор - надійний вибір", "Різноманітні режими вібрації"]}


def test_parse_variants_handles_fences_and_chatter():
    from generator import _parse_variants

    text = 'Ось варіанти:\n```json\n{"headline": ["A", "B"], "description": ["C"]}\n```\nГотово!'
    assert _parse_variants(text, ["headline", "description"]) == {"headline": ["A", "B"], "description": ["C"]}


def test_parse_variants_raises_readable_error_when_nothing_usable():
    import pytest

    from generator import _parse_variants

    with pytest.raises(ValueError, match="жодного варіанта"):
        _parse_variants("вибачте, не можу", ["headline"])


def _fake_response(code, body):
    class R:
        status_code = code
        text = str(body)

        def json(self):
            return body

    return R()


def test_overloaded_provider_is_retried_then_succeeds(monkeypatch):
    import time

    import requests

    from generator import OpenAICompatProvider

    answers = [_fake_response(503, {"error": "high demand"}), _fake_response(503, {"error": "high demand"}),
               _fake_response(200, {"choices": [{"message": {"content": "ок"}, "finish_reason": "stop"}]})]
    calls = []
    monkeypatch.setattr(requests, "post", lambda *a, **k: calls.append(1) or answers.pop(0))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    provider = OpenAICompatProvider("k", "https://example.test", "m", "Test")
    assert provider._ask("hi") == "ок"
    assert len(calls) == 3


def test_persistent_overload_gives_a_helpful_error(monkeypatch):
    import time

    import pytest
    import requests

    from generator import OpenAICompatProvider

    monkeypatch.setattr(requests, "post", lambda *a, **k: _fake_response(503, {"error": "high demand"}))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    with pytest.raises(ValueError, match="503.*gemini-flash-lite-latest"):
        OpenAICompatProvider("k", "https://example.test", "m", "Test")._ask("hi")


def test_client_errors_are_not_retried(monkeypatch):
    import time

    import pytest
    import requests

    from generator import OpenAICompatProvider

    calls = []
    monkeypatch.setattr(requests, "post", lambda *a, **k: calls.append(1) or _fake_response(400, {"error": "bad key"}))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    with pytest.raises(ValueError, match="400"):
        OpenAICompatProvider("k", "https://example.test", "m", "Test")._ask("hi")
    assert len(calls) == 1
