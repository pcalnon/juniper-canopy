"""The dashboard's sign-in page and sign-out.

With an API key configured, a browser signs in once with that key and holds a session
cookie; it cannot attach ``X-API-Key`` itself. ``middleware.SecurityMiddleware`` sends an
unsigned visitor here. With no key configured the dashboard is open and this page
redirects to it.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from canopy_constants import SecurityConstants
from communication.websocket_manager import websocket_manager
from security import get_api_key_auth, is_cross_origin, session_signed_in, sign_in_session, sign_out_session

logger = logging.getLogger("juniper_canopy.sign_in")
router = APIRouter(include_in_schema=False)

_DASHBOARD = "/dashboard/"
_ERROR = '<p class="error" role="alert">That key is not correct.</p>'
_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sign in - Juniper Canopy</title>
<style>
:root { color-scheme: light dark; }
body { margin: 0; min-height: 100vh; display: grid; place-items: center; font: 16px/1.5 system-ui, sans-serif; background: light-dark(#f8f9fa, #1a1a1a); color: light-dark(#212529, #e9ecef); }
form { box-sizing: border-box; width: min(24rem, calc(100vw - 2rem)); padding: 2rem; border: 1px solid light-dark(#dee2e6, #444); border-radius: 8px; background: light-dark(#fff, #2d2d2d); }
h1 { margin: 0 0 1.5rem; font-size: 1.5rem; }
label { display: block; margin-bottom: .25rem; font-weight: 600; }
input, button { box-sizing: border-box; width: 100%; padding: .5rem .75rem; font: inherit; border-radius: 4px; }
input { border: 1px solid light-dark(#868e96, #888); background: transparent; color: inherit; }
button { margin-top: 1rem; border: 0; background: #0b5ed7; color: #fff; cursor: pointer; }
.hint { margin: .5rem 0 0; font-size: .875rem; color: light-dark(#495057, #adb5bd); }
.error { margin: 0 0 1rem; color: light-dark(#b02a37, #ea868f); }
</style>
</head>
<body>
<form method="post" action="/login">
<h1>Juniper Canopy</h1>
<!--error-->
<label for="api_key">API key</label>
<input id="api_key" name="api_key" type="password" autocomplete="current-password" required autofocus aria-describedby="hint">
<p class="hint" id="hint">The value of CANOPY_API_KEY on the server.</p>
<button type="submit">Sign in</button>
</form>
</body>
</html>
"""


def _page(error: str = "", status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(_PAGE.replace("<!--error-->", error), status_code=status_code, headers={"Cache-Control": "no-store"})


@router.get(SecurityConstants.SIGN_IN_PATH)
async def sign_in_page(request: Request) -> Response:
    if not get_api_key_auth().enabled or await session_signed_in(request):
        return RedirectResponse(_DASHBOARD, status_code=303)
    return _page()


@router.post(SecurityConstants.SIGN_IN_PATH)
async def sign_in(request: Request, api_key: Annotated[str, Form()] = "") -> Response:
    if not get_api_key_auth().validate(api_key):
        logger.warning("Dashboard sign-in refused for %s", request.client.host if request.client else "unknown")
        return _page(_ERROR, status_code=401)
    await sign_in_session(request)
    return RedirectResponse(_DASHBOARD, status_code=303)


@router.post(SecurityConstants.SIGN_OUT_PATH)
async def sign_out(request: Request) -> Response:
    """End the session. Without one there is nothing to end, so the answer is the same."""
    if is_cross_origin(request):
        raise HTTPException(status_code=403, detail="Origin not allowed.")
    session_id = await sign_out_session(request)
    if session_id is not None:
        await websocket_manager.close_session(session_id)
    return RedirectResponse(SecurityConstants.SIGN_IN_PATH, status_code=303)
