import pytest

from rk_gifboard.history import UploadHistory


def test_remembers_successes_between_runs(tmp_path):
    path = tmp_path / "sub" / "history.json"
    first = UploadHistory(path)
    assert (first.count, first.is_last("a")) == (0, False)
    first.record("a")
    first.record("b")
    again = UploadHistory(path)
    assert (again.count, again.is_last("b"), again.is_last("a")) == (2, True, False)


@pytest.mark.parametrize("content", ["", "{", "[]", '{"count": "x"}', '{"count": -1, "last": 3}'])
def test_damaged_file_starts_from_zero(tmp_path, content):
    (tmp_path / "h.json").write_text(content)
    assert UploadHistory(tmp_path / "h.json").count == 0
