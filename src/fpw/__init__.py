

def has_raw(folder) -> bool:
    """True if a data/raw/<source> folder holds real downloads, not just the _sources.tsv that git keeps.

    A fresh checkout (e.g. the GitHub Actions runner) has those folders with only _sources.tsv inside,
    so checking that the folder exists isn't enough to know whether to fall back to data/snapshot/.
    """
    from pathlib import Path
    folder = Path(folder)
    return folder.is_dir() and any(p.is_file() and p.name != "_sources.tsv" for p in folder.rglob("*"))
