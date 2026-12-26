"""The runs that show what each change saves."""

from __future__ import annotations

from measure_savings import ALL, NONE, SWITCHES, variants


def test_every_switch_is_measured_alone_and_left_out() -> None:
    runs = variants()
    assert len(SWITCHES) == 5
    for switch in SWITCHES:
        alone, _ = runs[f"only {switch}"]
        without, _ = runs[f"all but {switch}"]
        assert [s for s in SWITCHES if getattr(alone, s)] == [switch]
        assert [s for s in SWITCHES if not getattr(without, s)] == [switch]
    assert runs["none"] == (NONE, False) and runs["all"] == (ALL, False)
    assert runs["all, other words"] == (ALL, True)
