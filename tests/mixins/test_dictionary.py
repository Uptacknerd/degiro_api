"""Tests for the reference-data (dictionary) endpoint behavior."""

from .._fixtures import (
    DICTIONARY_PAYLOAD,
    Exchange,
    json_response,
    route_by_path,
)


class TestGetExchanges:
    async def test_parses_exchange_entries(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v1/config/dictionary": json_response(DICTIONARY_PAYLOAD)})
        )
        client = mock.client()
        exchanges = await client.get_exchanges()

        assert isinstance(exchanges["710"], Exchange)
        assert exchanges["710"].id == "710"
        assert exchanges["710"].name == "Euronext Paris"
        assert exchanges["710"].mic_code == "XPAR"
        assert exchanges["710"].country == "FR"
        assert exchanges["194"].name == "Xetra"

        request = mock.requests[0]
        assert request.url.path == "/productsearch/secure/v1/config/dictionary"

    async def test_missing_exchanges_key_returns_empty(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v1/config/dictionary": json_response({"indices": []})})
        )
        client = mock.client()
        assert await client.get_exchanges() == {}

    async def test_entries_without_id_are_skipped(self, mock_degiro):
        payload = {"exchanges": [{"name": "No id"}, {"id": 1, "name": "Ok"}]}
        mock = mock_degiro(
            route_by_path({"v1/config/dictionary": json_response(payload)})
        )
        client = mock.client()
        exchanges = await client.get_exchanges()
        assert set(exchanges) == {"1"}