from app.generation.context import (
    _normalize_for_match,
    build_client_context,
    provenance_map,
    strip_think,
)


def test_build_context_skips_blanks():
    ctx = build_client_context({"name": "A", "presenting_concerns": "anxiety", "strengths": ""})
    assert "anxiety" in ctx and "strengths" not in ctx.lower()


def test_strip_think_removes_reasoning():
    assert strip_think("A<think>secret</think>B") == "AB"
    assert "reason" not in strip_think("x <think>\nmulti\nline reason\n</think> y")


def test_provenance_marks_headings_deterministic_and_quotes_verbatim():
    note = "**Problem**\nClient said I feel hopeless today.\nTherapist used CBT."
    user = "I feel hopeless today"
    pm = provenance_map(note, user, "PIRP")
    kinds = {seg["kind"] for seg in pm}
    assert "deterministic" in kinds   # the **Problem** heading
    assert any(seg["kind"] == "verbatim" for seg in pm)  # the quoted sentence
    assert any(seg["kind"] == "model" for seg in pm)     # the CBT sentence


def test_provenance_verbatim_with_multisentence_input():
    note = ('**Problem**\nClient said "I feel hopeless today" during session.\n'
            'Therapist used CBT techniques.')
    user = "I feel hopeless today. I haven't been sleeping well. Work has been stressful."
    pm = provenance_map(note, user, "PIRP")
    by_kind = {seg["kind"] for seg in pm}
    assert "deterministic" in by_kind                      # the **Problem** heading
    # the sentence quoting the client verbatim must be tagged verbatim, not model
    assert any(seg["kind"] == "verbatim" and "hopeless" in seg["text"] for seg in pm)
    # the CBT sentence has no verbatim overlap -> model
    assert any(seg["kind"] == "model" and "CBT" in seg["text"] for seg in pm)


def test_normalize_strips_apostrophe_variants():
    # straight and curly apostrophes must normalize to the same string so a
    # note's "client's" matches the record's "clients"/"client's" either way
    a = _normalize_for_match("the client's mother")
    b = _normalize_for_match("the client's mother")   # curly apostrophe
    c = _normalize_for_match("the clients mother")
    assert a == b == c
