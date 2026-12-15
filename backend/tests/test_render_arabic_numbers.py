"""Arabic text: a percentage in Western digits reads the same wherever it stands, and vowel marks do not split words."""

from horus_render.richtext import inline, word_count


def test_a_percentage_is_held_left_to_right_after_an_arabic_word_and_at_the_start_of_a_cell():
    after_word = str(inline("ارتفعت التغطية إلى 97% بنهاية 2031", lang="ar"))
    at_start = str(inline("97% من المنشآت", lang="ar"))
    for html in (after_word, at_start):
        assert '<bdi dir="ltr" class="num">97%</bdi>' in html


def test_arabic_indic_numerals_are_left_to_the_algorithm_which_sets_them_consistently():
    html = str(inline("ارتفعت التغطية إلى 97%", lang="ar", numerals="arab"))
    assert "٩٧٪" in html and '<bdi dir="ltr" class="num">٩٧٪' not in html


def test_plain_numbers_and_english_text_are_unchanged():
    assert '<bdi dir="ltr"' not in str(inline("في عام 2031", lang="ar"))
    assert str(inline("Coverage rose to 97%", lang="en")) == "Coverage rose to 97%"


def test_vowel_marks_do_not_split_arabic_words():
    assert word_count("يُفضي الإلزامُ الكامل") == 3
    assert word_count("Three plain words") == 3
