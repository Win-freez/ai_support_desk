from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


def get_owner(
    request: Request,
    auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if auth:
        for owner, token in request.app.state.keys.items():
            if compare_digest(auth.credentials.encode(), token.encode()):
                return str(owner)
    raise HTTPException(401, "Invalid API key", headers={"WWW-Authenticate": "Bearer"})


Owner = Annotated[str, Depends(get_owner)]
