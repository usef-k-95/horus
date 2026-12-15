"""Latin fragments inside Arabic text: isolated, and a record id or a range never split over two lines, which made
"(EVD-0002)" show as "(-EVD" over "(0002" in a key-figure label of the Arabic note."""
from pathlib import Path

from horus_render import richtext

BASE_CSS = Path(richtext.__file__).parent / "templates" / "css" / "base.css"


def test_an_id_in_arabic_text_is_isolated_and_kept_on_one_line():
    html = richtext.plain("كلفة الامتثال من إيرادات المنشأة متناهية الصغر (EVD-0002)", "ar")
    assert html.endswith('(<bdi dir="ltr" class="lat"><span class="nobr">EVD-0002</span></bdi>)')  # the brackets stay in the Arabic text
    sources = richtext.plain("المصدر: SRC-0001؛ SRC-0002.", "ar")
    assert sources.count('<span class="nobr">') == 2 and "؛ <bdi" in sources
    assert richtext.plain("بين 2026–2027 تقريبًا", "ar") == 'بين <bdi dir="ltr" class="num"><span class="nobr">2026–2027</span></bdi> تقريبًا'
    assert ".nobr{white-space:nowrap}" in BASE_CSS.read_text(encoding="utf-8")


def test_words_long_links_and_english_text_still_wrap_as_before():
    assert richtext.plain("تقرير OECD Economic Outlook", "ar") == 'تقرير <bdi dir="ltr" class="lat">OECD Economic Outlook</bdi>'
    assert "nobr" not in richtext.plain("الرابط example.gov/a/very/long/path/to/the/full/report.pdf", "ar")
    assert richtext.plain("Take-up stalled (EVD-0001)", "en") == "Take-up stalled (EVD-0001)"
