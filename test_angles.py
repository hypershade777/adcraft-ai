"""Creative pack: 5 angles + overlays + visual brief, judged by code."""
import json

import pytest

from angles import ANGLES, build_prompt, campaign_cta, generate_angles, has_placeholders, overlay_problem, parse_angles
from generator import DemoProvider
from validator import has_errors, load_rules, validate_field

RULES = load_rules()
ROW = {"product": "Кава Арома", "usp": "Свіжообсмажені зерна щотижня"}


@pytest.mark.parametrize("platform", ["google_ads", "meta", "tiktok"])
def test_demo_pack_has_five_angles_with_only_the_platform_fields(platform):
    pack = generate_angles(ROW, platform, DemoProvider(), "ecommerce", RULES)
    assert [a["angle"] for a in pack["angles"]] == list(ANGLES)
    for a in pack["angles"]:
        assert set(a["fields"]) == set(RULES["platforms"][platform]["generated_fields"])  # no headline on TikTok
        assert len(a["overlays"]) == 3 and a["visual_brief"]
        for field, text in a["fields"].items():
            assert not has_errors(validate_field(platform, field, text, RULES)), (a["angle"], field, text)


def test_demo_never_invents_proof_or_discounts():
    pack = generate_angles(ROW, "tiktok", DemoProvider(), "ecommerce", RULES)
    assert has_placeholders(pack)
    by = {a["angle"]: a["fields"]["ad_text"] for a in pack["angles"]}
    assert "[кількість відгуків" in by["social_proof"] and "[умова акції" in by["fomo"]

    real = generate_angles({**ROW, "proof": "4,8 ★ на Rozetka", "offer": "−20% до 31 грудня"}, "tiktok", DemoProvider(), "ecommerce", RULES)
    assert not has_placeholders(real)


def test_cta_comes_from_campaign_table_and_user_cta_wins():
    assert campaign_cta("lead_form", "uk", "meta")["primary"] == "Залишити заявку"
    assert campaign_cta("install", "en", "tiktok")["primary"] == "Install now"
    own = campaign_cta("ecommerce", "uk", "google_ads", "Замовити каву")
    assert own["primary"] == "Замовити каву" and "Купити зараз" in own["alternatives"]


def test_overlay_length_is_checked():
    assert overlay_problem("Свіжа кава щотижня") is None
    assert "слів" in overlay_problem("один два три чотири п'ять шість сім")


def test_prompt_carries_limits_placeholders_and_no_pain_targeting():
    prompt = build_prompt(ROW, "google_ads", "ecommerce", campaign_cta("ecommerce", "uk", "google_ads"), RULES)
    assert '"headline": at most 30 characters' in prompt and '"description": at most 90 characters' in prompt
    assert "[кількість відгуків або оцінка]" in prompt and "Never invent" in prompt
    assert "never the reader" in prompt


def test_parse_angles_handles_fences_and_a_cut_off_reply():
    full = {"angles": [
        {"angle": "pain", "ad_text": "A", "overlays": ["x", "y", "z"], "visual_brief": "v"},
        {"angle": "Social Proof", "ad_text": "B", "overlays": ["x"], "visual_brief": "v"},
    ]}
    text = "```json\n" + json.dumps(full) + "\n```"
    got = parse_angles(text, ["ad_text"])
    assert [a["angle"] for a in got] == ["pain", "social_proof"]

    cut = json.dumps(full)[:-40]  # second angle is unfinished
    assert [a["angle"] for a in parse_angles(cut, ["ad_text"])] == ["pain"]

    with pytest.raises(ValueError, match="жодного кута"):
        parse_angles("вибачте", ["ad_text"])


def test_model_pack_goes_through_the_model_and_is_validated_by_code():
    reply = json.dumps({"angles": [{"angle": a, "ad_text": "🔥 КУПУЙ ЗАРАЗ!!!", "overlays": ["a", "b", "c"], "visual_brief": "v"}
                                   for a in ANGLES]}, ensure_ascii=False)

    class FakeModel:
        prompts = []

        def _ask(self, prompt, max_tokens=1200):
            FakeModel.prompts.append(prompt)
            return reply

    pack = generate_angles(ROW, "tiktok", FakeModel(), "ecommerce", RULES)
    assert len(FakeModel.prompts) == 1 and len(pack["angles"]) == 5
    issues = validate_field("tiktok", "ad_text", pack["angles"][0]["fields"]["ad_text"], RULES)
    assert {"excessive_caps", "repeated_punct"} <= {i.rule for i in issues}  # the model's spam is caught by code
