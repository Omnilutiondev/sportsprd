from app.adapters.evidence import MAX_SNIPPET, clean


def test_clean_strips_tags_and_scripts():
    raw = '<p>Injury update</p><script>alert("x")</script><b>Goalie</b> out'
    out = clean(raw)
    assert "<" not in out and ">" not in out
    assert "script" not in out.lower()
    assert "Injury update" in out
    assert "Goalie" in out


def test_clean_unescapes_entities():
    assert clean("Stars &amp; Stripes &#8212; tonight") == "Stars & Stripes — tonight"


def test_clean_limits_length():
    assert len(clean("word " * 400)) <= MAX_SNIPPET


def test_clean_handles_empty():
    assert clean(None) == ""
    assert clean("") == ""
