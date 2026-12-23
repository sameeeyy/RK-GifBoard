import pytest

from rk_gifboard.providers import ContentFilter, Klipy
from rk_gifboard.settings import KeyStore, Settings


class Backend:
    def __init__(self):
        self.values = {}

    def get_password(self, service, name):
        return self.values.get((service, name))

    def set_password(self, service, name, value):
        self.values[service, name] = value

    def delete_password(self, service, name):
        del self.values[service, name]


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "settings.json", KeyStore(Backend()))


def test_defaults(settings):
    assert (settings.provider, settings.content) == ("giphy", ContentFilter.FAMILY)
    assert settings.make_provider() is None


def test_key_never_reaches_the_file(settings, tmp_path):
    settings.save("klipy", ContentFilter.TEEN, key="  ma-cle-secrete ")
    again = Settings(tmp_path / "settings.json", settings.keys)
    assert (again.provider, again.content) == ("klipy", ContentFilter.TEEN)
    assert again.keys.get("klipy") == "ma-cle-secrete"
    assert isinstance(again.make_provider(), Klipy)
    assert all("ma-cle-secrete" not in p.read_text() for p in tmp_path.iterdir())


def test_each_provider_has_its_own_key_and_an_empty_field_keeps_it(settings):
    settings.save("giphy", ContentFilter.FAMILY, key="a")
    settings.save("klipy", ContentFilter.FAMILY, key="b")
    settings.save("giphy", ContentFilter.OFF, key="")
    assert (settings.keys.get("giphy"), settings.keys.get("klipy")) == ("a", "b")


def test_key_can_be_forgotten(settings):
    settings.save("giphy", ContentFilter.FAMILY, key="a")
    settings.keys.forget("giphy")
    settings.keys.forget("giphy")
    assert settings.make_provider() is None


@pytest.mark.parametrize("content", ["", "[]", '{"provider": "tenor", "content": "x"}', '{"provider": 3}'])
def test_damaged_file_gives_defaults(tmp_path, content):
    (tmp_path / "s.json").write_text(content)
    settings = Settings(tmp_path / "s.json", KeyStore(Backend()))
    assert (settings.provider, settings.content) == ("giphy", ContentFilter.FAMILY)


def test_a_key_saved_by_rk_studio_is_still_used_then_replaced_and_forgotten():
    backend = Backend()
    backend.values["RK Studio", "giphy"] = "ancienne"
    keys = KeyStore(backend)
    assert keys.get("giphy") == "ancienne"
    keys.set("giphy", "nouvelle")
    assert keys.get("giphy") == "nouvelle"
    keys.forget("giphy")
    assert keys.get("giphy") is None
    assert backend.values == {}
