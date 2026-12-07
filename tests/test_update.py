import pandas as pd
import pytest

from fpw import update

PAGE = '''
<span class="resource-info" title="x" id="1441"> <i class="far"></i> October 2026 CPI Report </span> </div>
<div><a target="_blank" href="https://microdata.nigerianstat.gov.ng/index.php/catalog/154/download/1441"
 title="CPI_OCTOBER_2026.zip" data-filename="CPI_OCTOBER_2026.zip" data-dctype="Document">
'''


def test_catalog_listing_parses():
    (i, title, url, fn), = update._ITEM.findall(PAGE)
    assert (i, fn) == ("1441", "CPI_OCTOBER_2026.zip") and url.endswith("/download/1441")
    assert "October 2026 CPI Report" in title


@pytest.mark.parametrize("title,month", [
    ("October 2026 CPI Report", "2026-10"),
    ("Selected Food Price Watch May 2026", "2026-05"),
    ("Selected Food Price Watch March Tables", None),
])
def test_title_month(title, month):
    m = update.title_month(title)
    assert (m.strftime("%Y-%m") if m is not None else None) == month


def test_check_prices_rejects_a_misread_file():
    old = pd.DataFrame({"item_raw": list("abcdef"), "date": pd.Timestamp("2026-04-01"), "price_ngn": 100.0})
    update.check_prices(old.assign(price_ngn=120.0), old, ["item_raw"], "ok")      # normal inflation
    with pytest.raises(RuntimeError):
        update.check_prices(old.assign(price_ngn=1000.0), old, ["item_raw"], "x10")  # e.g. kobo vs naira
