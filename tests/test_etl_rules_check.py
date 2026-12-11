"""Сквозная проверка правил очистки: у каждого правила есть эффект на настоящих файлах."""

from scripts import etl_rules_check


def test_every_cleaning_rule_changes_the_real_result(capsys):
    assert etl_rules_check.main() == 0
    output = capsys.readouterr().out
    assert "НЕ СРАБОТАЛО" not in output
    assert output.count("[сработало]") == 9
    assert output.count("[нечего проверять]") == 1
    assert "U+0041 U+0042" in output
    assert "U+0410 U+0412" in output
