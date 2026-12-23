from urllib.parse import quote

from .base import (
    MAX_GIF_BYTES,
    PAGE_SIZE,
    ContentFilter,
    GifPage,
    GifResult,
    HttpProvider,
    ProviderError,
    first_secure,
    number,
)

_RATINGS = {ContentFilter.FAMILY: "g", ContentFilter.TEEN: "pg-13", ContentFilter.OFF: "r"}


class Giphy(HttpProvider):
    code = "giphy"
    name = "GIPHY"
    attribution = "Powered By GIPHY"
    placeholder = "Rechercher sur GIPHY"
    key_page = "https://developers.giphy.com/dashboard/"

    _BASE = "https://api.giphy.com/v1/gifs"

    def search(self, query: str, cursor: str | None) -> GifPage:
        return self._page("search", cursor, 4999, {"q": query, "lang": "fr"})

    def trending(self, cursor: str | None) -> GifPage:
        return self._page("trending", cursor, 499, {})

    def by_id(self, id: str) -> GifResult:
        body = self._get(f"{self._BASE}/{quote(id, safe='')}", {"api_key": self._key}, missing=404)
        result = self._parse(lambda b: _result(b["data"]), body)
        if result is None:
            raise ProviderError("not_found")
        return result

    def _page(self, endpoint: str, cursor: str | None, last_offset: int, extra: dict[str, str]) -> GifPage:
        offset = int(cursor or 0)
        params = {"api_key": self._key, "limit": PAGE_SIZE, "offset": offset, "rating": _RATINGS[self._content]}

        def parse(body: dict) -> GifPage:
            items = tuple(filter(None, map(_result, body["data"])))
            pagination = body["pagination"]
            following = offset + pagination["count"]
            more = pagination["count"] > 0 and following < pagination.get("total_count", 0) and following <= last_offset
            return GifPage(items, str(following) if more else None)

        return self._parse(parse, self._get(f"{self._BASE}/{endpoint}", params | extra))


def _result(item: dict) -> GifResult | None:
    images = item["images"]
    preview = first_secure([images.get("fixed_width_small"), images.get("fixed_width")])
    # La meilleure qualité d'abord, sauf si elle dépasse la taille permise.
    original = images.get("original")
    if original and number(original.get("size")) > MAX_GIF_BYTES:
        original = None
    gif = first_secure([original, *(images.get(n) for n in ("downsized_medium", "downsized", "fixed_width"))])
    if not preview or not gif:
        return None
    return GifResult(
        str(item["id"]),
        item.get("title") or "GIF",
        preview["url"],
        gif["url"],
        item.get("url"),
        number(gif.get("width")),
        number(gif.get("height")),
    )
