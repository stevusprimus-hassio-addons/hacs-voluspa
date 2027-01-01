"""Voluspa API. Never follow redirects with the app credential."""

import aiohttp
from homeassistant.exceptions import HomeAssistantError

DOMAIN = "voluspa"


class Unauthorized(HomeAssistantError):
    """The app rejected the API key."""


class Unavailable(HomeAssistantError):
    """The app is offline or returned an unexpected response."""


class Client:
    def __init__(self, session, url, api_key):
        self.session = session
        self.url = url
        self._key = api_key

    async def request(self, method, path, *, probe=False, **kwargs):
        try:
            async with self.session.request(
                method,
                f"{self.url}/v1/{path}",
                allow_redirects=False,
                headers={"Authorization": f"Bearer {self._key}"},
                timeout=aiohttp.ClientTimeout(total=8),
                **kwargs,
            ) as response:
                if response.status == 401:
                    raise Unauthorized("Invalid Voluspa API key")
                if response.status == 404 and probe:
                    return await response.json()
                if response.status in (403, 404, 409, 422, 429):
                    raise HomeAssistantError(
                        {
                            403: "Camera is not allowed in Voluspa",
                            404: "Voluspa profile or event not found",
                            409: "Request ID already in use",
                            422: "Invalid Voluspa request",
                            429: "Voluspa queue is full",
                        }[response.status]
                    )
                if response.status not in (200, 202):
                    raise Unavailable(f"Voluspa returned HTTP {response.status}")
                result = await response.json()
                if not isinstance(result, dict):
                    raise Unavailable("Unexpected Voluspa response")
                return result
        except (aiohttp.ClientError, TimeoutError, ValueError):
            raise Unavailable("Cannot connect to Voluspa") from None

    async def capabilities(self):
        info = await self.request("GET", "capabilities", probe=True)
        if info == {"detail": "Not Found"}:
            # 0.6.4 authenticates before looking up an event. No capture is made.
            if await self.request("GET", "events/" + "0" * 32, probe=True) == {
                "detail": "Unknown event"
            }:
                return {"profiles": [], "cameras": []}
        if (
            isinstance(info, dict)
            and info.get("app") == DOMAIN
            and info.get("api_version") == 1
            and all(
                isinstance(info.get(k), list)
                and all(isinstance(v, str) for v in info[k])
                for k in ("profiles", "cameras")
            )
        ):
            return info
        raise Unavailable("Unexpected Voluspa capabilities")
