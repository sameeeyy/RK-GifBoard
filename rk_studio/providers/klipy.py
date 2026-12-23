from urllib.parse import quote

from .base import PAGE_SIZE, ContentFilter, GifPage, GifResult, HttpProvider, first_secure, number

_FILTERS = {ContentFilter.FAMILY: "high", ContentFilter.TEEN: "medium", ContentFilter.OFF: "off"}


class Klipy(HttpProvider):
    name = "KLIPY"
    attribution = "Powered by KLIPY"
    placeholder = "Search KLIPY"  # texte imposé par KLIPY
    key_page = "https://partner.klipy.com/"

    _bad_key_codes = (401, 403, 404)

    def search(self, query: str, cursor: str | None) -> GifPage:
        return self._page("search", cursor, {"q": query})

    def trending(self, cursor: str | None) -> GifPage:
        return self._page("trending", cursor, {})

    def _page(self, endpoint: str, cursor: str | None, extra: dict[str, str]) -> GifPage:
        page = int(cursor or 1)
        # Les paramètres publicitaires, facultatifs, ne sont pas envoyés.
        params = {
            "page": page,
            "per_page": PAGE_SIZE,
            "content_filter": _FILTERS[self._content],
            "format_filter": "gif",
        }

        def parse(body: dict) -> GifPage:
            data = body["data"]
            items = tuple(filter(None, map(_result, data["data"])))
            return GifPage(items, str(page + 1) if data.get("has_next") else None)

        url = f"https://api.klipy.com/api/v1/{quote(self._key, safe='')}/gifs/{endpoint}"
        return self._parse(parse, self._get(url, params | extra))


def _result(item: dict) -> GifResult | None:
    files = item.get("file") or {}

    def pick(*sizes: str) -> dict | None:
        return first_secure([(files.get(size) or {}).get("gif") for size in sizes])

    preview, gif = pick("sm", "xs", "md", "hd"), pick("hd", "md", "sm")
    if not preview or not gif:
        return None  # publicité ou élément sans GIF
    return GifResult(
        str(item.get("slug") or item["id"]),
        item.get("title") or "GIF",
        preview["url"],
        gif["url"],
        None,
        number(gif.get("width")),
        number(gif.get("height")),
    )
