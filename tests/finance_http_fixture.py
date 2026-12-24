"""Only installed in the isolated finance test interpreter by run_native.py."""
import httpx

_original = httpx.AsyncHTTPTransport.handle_async_request


async def _fake_balance(self, request):
    if request.url.host == "newapi.invalid":
        if request.url.path == "/api/user/self":
            assert request.headers["Authorization"] == "Bearer fixture-site"
            assert request.headers["New-Api-User"] == "12345"
            return httpx.Response(200, json={"success": True, "data": {"quota": 1250000}})
        assert request.url.path == "/api/status"
        assert "Authorization" not in request.headers and "New-Api-User" not in request.headers
        return httpx.Response(200, json={"success": True, "data": {
            "quota_display_type": "CNY", "quota_per_unit": 500000, "usd_exchange_rate": 7.2}})
    if str(request.url) == "https://api.deepseek.com/user/balance":
        balances = {"Bearer fixture-only": "23.45", "Bearer fixture-backup": "8.60"}
        amount = balances[request.headers["Authorization"]]
        return httpx.Response(200, json={"is_available": True, "balance_infos": [
            {"currency": "CNY", "total_balance": amount}]})
    return await _original(self, request)


httpx.AsyncHTTPTransport.handle_async_request = _fake_balance
