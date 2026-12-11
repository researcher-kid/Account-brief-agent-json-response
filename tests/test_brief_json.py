import json

from agent_server import brief_json as bj

META = {"model": "test-model", "version": "account-brief-agent-v2"}
RECORD = {"Id": "0014100001cjOlrAAE", "Name": "6418 Fisher, LP", "Type": "Commercial",
          "BillingCity": "Dallas", "BillingState": "TX", "LastModifiedDate": "2026-02-27T10:00:00Z"}
GUIDE = {"document": "Guide", "updated": "2026-07-06"}


def _req(**kw):
    return bj.parse_request(json.dumps({"correlationId": "c-1", "audience": "seller", **kw}))


def _citations(req=None):
    return bj.build_citations(RECORD, GUIDE, req or _req(), "2026-12-10")


def test_parse_json_request_prefers_salesforce_id():
    r = _req(account={"salesforceId": "0014100001cjOlrAAE", "name": "Fisher"})
    assert (r["correlationId"], r["salesforceId"], r["name"]) == ("c-1", "0014100001cjOlrAAE", "Fisher")


def test_parse_accepts_account_id_and_rejects_bad_id():
    assert _req(account={"accountId": "0014100001cjOlrAAE"})["salesforceId"] == "0014100001cjOlrAAE"
    assert _req(account={"salesforceId": "bad id!", "name": "X"})["salesforceId"] is None


def test_plain_text_is_a_name_and_gets_a_correlation_id():
    r = bj.parse_request("fisher")
    assert r["name"] == "fisher" and r["correlationId"]


def test_empty_request_has_no_account():
    r = bj.parse_request("")
    assert r["name"] is None and r["salesforceId"] is None


def test_pick_account_ignores_punctuation_and_suffix():
    rows = [{"Name": "Acme Corp."}, {"Name": "Acme Holdings"}]
    assert bj.pick_account(rows, "ACME Corp", False)[0]["Name"] == "Acme Corp."


def test_pick_account_ambiguous_and_missing():
    rows = [{"Name": "Fisher A"}, {"Name": "Fisher B"}]
    assert bj.pick_account(rows, "fisher", False) == (None, "insufficient_input")
    assert bj.pick_account([], "zzz", False) == (None, "no_evidence")
    assert bj.pick_account([{"Name": "Fisher A"}], "fish", False)[0]["Name"] == "Fisher A"
    assert bj.pick_account([{"Name": "Fisher A"}], "fish", True)[0] is None


def test_citations_use_salesforce_id_and_have_required_fields():
    c = _citations()
    assert set(c) == {"0014100001cjOlrAAE", "training-guide"}
    required = {"id", "title", "source", "updated", "scope", "confidence", "excerpt", "documentId",
                "accessDecision", "freshness", "claimUse", "audience"}
    assert required <= set(c["0014100001cjOlrAAE"])
    assert c["0014100001cjOlrAAE"]["updated"] == "2026-02-27"


def test_parse_model_output_strips_fences():
    assert bj.parse_model_output('```json\n{"a": 1}\n```') == {"a": 1}
    try:
        bj.parse_model_output("no json here")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def _st(text, label="fact", ids=("0014100001cjOlrAAE",)):
    return {"text": text, "label": label, "citationIds": list(ids)}


def test_assemble_ok_shape_and_rules():
    out = bj.assemble(
        {
            "sections": {
                "why_now": [_st("Billing address is in Dallas, TX."),
                            _st("Uncited", ids=("nope",)),            # dropped: unknown citation
                            _st("Bad label", label="maybe"),           # dropped: bad label
                            _st("Costs $40 per MWh")],                 # dropped: pricing
                "risks_questions": [_st("Likely objection: tenor.", "hypothesis", ("training-guide",))],
            },
            "creditCollateralTenor": [
                {"field": "contracting_entity", "question": "Which entity?",
                 "knownFacts": [_st("Contract legal name differs.")]},
                {"field": "bogus", "question": "x"},
            ],
            "meetingPreparation": [_st("Open on how the customer buys power.", "hypothesis", ("training-guide",))],
            "knownGaps": [{"text": "Load record is not available."}, "ICR not available."],
        },
        request=_req(), record=RECORD, citations=_citations(), **META,
    )
    assert out["status"] == "ok" and out["schemaVersion"] == "1.0" and out["correlationId"] == "c-1"
    assert out["agent"] == {"name": "account-brief", "version": "account-brief-agent-v2", "model": "test-model"}
    assert out["account"] == {"accountId": RECORD["Id"], "name": "6418 Fisher, LP", "salesforceId": RECORD["Id"]}
    assert [s["key"] for s in out["sections"]] == [k for k, _ in bj.SECTIONS]
    by = {s["key"]: s for s in out["sections"]}
    assert len(by["why_now"]["statements"]) == 1
    assert by["leadership_ownership"] == {"key": "leadership_ownership", "title": "Leadership & Ownership",
                                          "status": "no_evidence", "statements": []}
    credit = by["credit_collateral_tenor"]
    assert credit["statements"] == [] and [f["field"] for f in credit["fieldsToConfirm"]] == list(bj.FIELDS_TO_CONFIRM)
    assert credit["fieldsToConfirm"][0]["knownFacts"][0]["text"] == "Contract legal name differs."
    assert len(out["meetingPreparation"]["statements"]) == 1
    assert [g["gapId"] for g in out["knownGaps"]] == ["gap-1", "gap-2"]
    cited = {i for s in out["sections"] for st in s["statements"] for i in st["citationIds"]}
    cited |= {i for st in out["meetingPreparation"]["statements"] for i in st["citationIds"]}
    cited |= {i for f in credit["fieldsToConfirm"] for st in f["knownFacts"] for i in st["citationIds"]}
    assert {c["id"] for c in out["citations"]} == cited  # every citation id resolves, none extra
    json.dumps(out)


def test_assemble_declines_when_nothing_usable():
    out = bj.assemble({"sections": {"why_now": [_st("x", ids=("nope",))]}}, request=_req(),
                      record=RECORD, citations=_citations(), **META)
    assert out["status"] == "declined" and out["declined"]["reason"] == "no_evidence" and out["citations"] == []


def test_assemble_passes_through_model_decline():
    out = bj.assemble({"decline": {"reason": "pricing_request"}}, request=_req(), record=RECORD,
                      citations=_citations(), **META)
    assert out["status"] == "declined" and out["declined"]["reason"] == "pricing_request"
    assert out["declined"]["message"] and out["citations"] == []


def test_invalid_model_decline_reason_is_ignored():
    out = bj.assemble({"decline": {"reason": "whatever"}, "meetingPreparation": [_st("Ask about load.", "hypothesis")]},
                      request=_req(), record=RECORD, citations=_citations(), **META)
    assert out["status"] == "ok"


def test_declined_envelope_echoes_correlation_id():
    out = bj.declined(_req(), "insufficient_input", **META)
    assert out["status"] == "declined" and out["correlationId"] == "c-1"
    assert out["declined"]["reason"] == "insufficient_input" and out["citations"] == []
    assert "sections" not in out


def test_confidence_uses_contract_values():
    c = bj.build_citations(RECORD, GUIDE, _req(opportunity={"stage": "x"}), "2026-12-10")
    assert c[RECORD["Id"]]["confidence"] == "verified"
    assert c["training-guide"]["confidence"] == "verified"
    assert c["request-opportunity"]["confidence"] == "needs_review"


def test_optional_blocks_validated_and_capped():
    g = ("training-guide",)
    out = bj.assemble(
        {
            "talkingPoints": [_st("Open with sustainability.", "hypothesis", g)] * 12 + [_st("Bad", ids=("nope",))],
            "nextSteps": [_st("Book a discovery call.", "hypothesis", g), _st("Costs $5 per MWh", "hypothesis", g)],
            "nuclearPpaOverview": [
                {"field": "summary", "statements": [_st("Long-term clean power.", "fact", g)]},
                {"field": "summary", "statements": [_st("Duplicate row.", "fact", g)]},
                {"field": "bogus", "statements": [_st("Unknown field.", "fact", g)]},
                {"field": "commodity", "statements": [_st("Uncited.", ids=("nope",))]},
            ],
        },
        request=_req(), record=RECORD, citations=_citations(), **META,
    )
    assert out["status"] == "ok"
    assert len(out["talkingPoints"]) == 10
    assert [s["text"] for s in out["nextSteps"]] == ["Book a discovery call."]
    assert [r["field"] for r in out["nuclearPpaOverview"]] == ["summary"]
    assert {c["id"] for c in out["citations"]} == {"training-guide"}
    assert "accountSnapshot" not in out and "opportunityScore" not in out


def test_empty_optional_blocks_are_omitted():
    out = bj.assemble({"meetingPreparation": [_st("Ask about load.", "hypothesis")]},
                      request=_req(), record=RECORD, citations=_citations(), **META)
    assert not {"talkingPoints", "nextSteps", "nuclearPpaOverview"} & set(out)
