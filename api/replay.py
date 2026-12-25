import json
from collections.abc import Callable
from hashlib import sha256
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from psycopg.types.json import Jsonb

from .errors import ApiError
from .session import Tenant


def once(
    tenant: Tenant,
    key: UUID,
    operation: str,
    payload: object,
    execute: Callable,
    *,
    status_code=200,
) -> Response:
    """Use the caller's transaction for reservation, mutation, and replay.

    Pass the concrete route including resource IDs and any version precondition.
    execute must return validated JSON-compatible data and must not commit.
    """
    raw = json.dumps(
        [operation, jsonable_encoder(payload)],
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    digest = sha256(raw.encode()).digest()
    db = tenant.db
    identity = (tenant.user_id, key)
    # Under READ COMMITTED a contender waits for the first transaction to finish.
    inserted = db.execute(
        """INSERT INTO requests(user_id,key,request_hash)
        VALUES (%s,%s,%s) ON CONFLICT(user_id,key) DO NOTHING RETURNING key""",
        (*identity, digest),
    ).fetchone()
    if not inserted:
        saved, code, result = db.execute(
            """SELECT request_hash,status_code,response
            FROM requests WHERE user_id=%s AND key=%s""",
            identity,
        ).fetchone()
        if saved != digest:
            raise ApiError(
                409, "IDEMPOTENCY_CONFLICT", "Key already used for another request"
            )
        return (
            Response(status_code=204)
            if code == 204
            else JSONResponse(result, status_code=code)
        )
    result = jsonable_encoder(execute())
    response = (
        Response(status_code=204)
        if status_code == 204
        else JSONResponse(result, status_code=status_code)
    )
    db.execute(
        """UPDATE requests SET status_code=%s,response=%s
        WHERE user_id=%s AND key=%s""",
        (status_code, Jsonb(result), *identity),
    )
    return response
