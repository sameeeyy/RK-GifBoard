import shutil

import pytest

from rk_gifboard.ui import app


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


def old_data(local):
    library = local / "RK Studio" / "library"
    library.mkdir(parents=True)
    (library / "a.rkstudio").write_bytes(b"animation")
    (local / "RK Studio" / "settings.json").write_text("{}")


def test_a_new_user_gets_the_new_folder(local):
    app.adopt_old_data()
    assert app.data_folder() == local / "RK GifBoard"
    assert list(local.iterdir()) == []


def test_data_from_rk_studio_is_copied_and_the_original_kept(local):
    old_data(local)
    app.adopt_old_data()
    assert app.data_folder() == local / "RK GifBoard"
    for name in ("RK Studio", "RK GifBoard"):
        assert (local / name / "library" / "a.rkstudio").read_bytes() == b"animation"
        assert (local / name / "settings.json").exists()
    assert len(list(local.iterdir())) == 2


def test_existing_new_data_is_never_replaced(local):
    old_data(local)
    (local / "RK GifBoard").mkdir()
    (local / "RK GifBoard" / "settings.json").write_text("nouveau")
    app.adopt_old_data()
    assert (local / "RK GifBoard" / "settings.json").read_text() == "nouveau"
    assert not (local / "RK GifBoard" / "library").exists()


def test_a_failed_copy_keeps_using_the_old_folder_then_retries(local, monkeypatch):
    old_data(local)

    def broken(source, target, **options):
        target.mkdir()
        (target / "settings.json").write_text("incomplet")
        raise OSError("disque plein")

    with monkeypatch.context() as patch:
        patch.setattr(shutil, "copytree", broken)
        app.adopt_old_data()
    assert app.data_folder() == local / "RK Studio"
    app.adopt_old_data()
    assert app.data_folder() == local / "RK GifBoard"
    assert (local / "RK GifBoard" / "settings.json").read_text() == "{}"
