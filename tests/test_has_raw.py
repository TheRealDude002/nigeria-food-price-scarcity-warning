from fpw import has_raw


def test_folder_with_only_sources_tsv_is_not_raw(tmp_path):
    d = tmp_path / "nbs" / "elibrary"
    d.mkdir(parents=True)
    (d / "_sources.tsv").write_text("x", encoding="utf-8")
    assert not has_raw(tmp_path / "nbs")
    assert not has_raw(tmp_path / "missing")
    (d / "prices.xlsx").write_bytes(b"x")
    assert has_raw(tmp_path / "nbs")
