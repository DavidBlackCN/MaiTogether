"""Only installed in the isolated finance test interpreter by run_native.py."""
import httpx

_original = httpx.AsyncHTTPTransport.handle_async_request


async def _fake_balance(self, request):
    if str(request.url) == "https://api.deepseek.com/user/balance":
        balances = {"Bearer fixture-only": "23.45", "Bearer fixture-backup": "8.60"}
        amount = balances[request.headers["Authorization"]]
        return httpx.Response(200, json={"is_available": True, "balance_infos": [
            {"currency": "CNY", "total_balance": amount}]})
    return await _original(self, request)


httpx.AsyncHTTPTransport.handle_async_request = _fake_balance
