import json

from archive.rehydrate.service import ORDER, Draft, Item


def test_text_render_order_and_markers():
    d = Draft("text")
    d.sections["open"] = [Item("x conflicts y")]
    d.sections["task"] = [Item("Goal: g")]
    d.sections["facts"] = [Item("Ece likes tea.")]
    out = d.render()
    assert out.index("## Task") < out.index("## Facts") < out.index("## Open conflicts")
    assert "- Ece likes tea." in out and "Goal: g" in out and "- Goal" not in out


def test_json_render_is_stable_and_skips_empty():
    d = Draft("json")
    d.sections["task"] = [Item("Goal: ğ")]
    out = d.render()
    assert json.loads(out) == {"task": ["Goal: ğ"]} and "ğ" in out
    assert ORDER == ("task", "pinned", "recent", "facts", "procedures", "open")
