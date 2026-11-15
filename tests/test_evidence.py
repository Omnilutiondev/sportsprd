from app.adapters.evidence import MAX_SNIPPET, _matches, clean


def test_matches_requires_word_boundary():
    teams = [{"event_id": "e1", "name": "Kings", "abbreviation": "LA"}]
    assert _matches("Arizona takes the ice", teams) == []
    assert _matches("LA hosts the Kings tonight", teams) == ["e1"]


def test_clean_strips_tags_and_scripts():
    raw = '<p>Injury update</p><script>alert("x")</script><b>Goalie</b> out'
    out = clean(raw)
    assert "<" not in out and ">" not in out
    assert "script" not in out.lower()
    assert "Injury update" in out
    assert "Goalie" in out


def test_clean_unescapes_entities():
    assert clean("Stars &amp; Stripes &#8212; tonight") == "Stars & Stripes — tonight"


def test_clean_removes_script_body():
    out = clean('<script>alert("x")</script>Injury update')
    assert "alert" not in out
    assert "Injury update" in out


def test_clean_does_not_reintroduce_escaped_tags():
    out = clean("&lt;script&gt;alert(1)&lt;/script&gt;")
    assert "<" not in out
    assert "script" not in out.lower()


def test_clean_limits_length():
    assert len(clean("word " * 400)) <= MAX_SNIPPET


def test_clean_handles_empty():
    assert clean(None) == ""
    assert clean("") == ""
