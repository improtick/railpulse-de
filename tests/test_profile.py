import polars as pl

from railpulse.profiling.profile import profile_frame, to_markdown


def test_profile_counts_nulls_duplicates_and_umlauts() -> None:
    df = pl.DataFrame({"eva": ["1", "1", "2"], "name": ["Köln Hbf", "Köln Hbf", None]})
    p = profile_frame(df, "stations", ["eva"])
    assert p.rows == 3
    assert p.duplicate_keys == 2  # both rows sharing eva=1 are flagged
    name = next(c for c in p.columns if c.name == "name")
    assert (name.nulls, name.non_ascii) == (1, 2)


def test_markdown_has_header_and_findings() -> None:
    p = profile_frame(pl.DataFrame({"a": [1, 2]}), "demo", ["a"])
    p.notes.append("all good")
    md = to_markdown(p)
    assert md.startswith("## demo")
    assert "- all good" in md
