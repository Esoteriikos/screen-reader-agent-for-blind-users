from sra.cli import main


def test_help_runs(capsys) -> None:
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "accessibility tree" in out
