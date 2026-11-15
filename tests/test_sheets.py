from billing.sheets import argument_separator, summary_values


def test_shouldUseSemicolonForRussianLocale():
    assert argument_separator("ru_RU") == ";"
    assert argument_separator("de_DE") == ";"
    assert argument_separator("en_US") == ","
    assert argument_separator(None) == ","


def test_shouldBuildSummaryFormulasWithSeparator():
    values = summary_values("Коммуналка", 2026, ";")

    assert values[2][1] == """=SUMIFS('Коммуналка'!J:J;'Коммуналка'!A:A;B1&"-*")"""
    assert values[3][1] == """=SUMIFS('Коммуналка'!J:J;'Коммуналка'!A:A;B1&"-*";'Коммуналка'!M:M;TRUE)"""
