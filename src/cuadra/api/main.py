"""
The public, read-only API (FR-30 to FR-38).

    uvicorn --factory cuadra.api.main:create_app
"""

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg.errors import UndefinedTable
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from starlette.middleware.body_limit import RequestBodyLimitMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import models, queries
from .limits import RateLimit
from .settings import Settings, load_settings

PREFIX = "/api/v1"
CACHE = "public, max-age=3600"

DESCRIPTION = """
Apartment listings for sale and rent in Bogotá, with price history and figures
by zone. Read-only, no key, {limit} requests per client. For bulk use, download
the release files (`/releases`).

Data: CC BY-NC-SA 4.0, attribution "Cuadra,
https://github.com/JsNcAr/cuadra-api". Boundaries: IDECA, CC BY 4.0.

Every response names the release it came from. To have a listing removed,
{contact}.
"""


class RequestId:
    """An id on every response, to match it with a log line."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request_id = str(uuid.uuid7()).encode()

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    *message["headers"],
                    (b"x-request-id", request_id),
                ]
            await send(message)

        await self.app(scope, receive, send_with_id)


class NotModified(Exception):
    def __init__(self, etag: str) -> None:
        self.etag = etag


def _cursor(request: Request) -> Iterator[queries.Cursor]:
    """One read-only transaction per request, so it sees a single release."""
    with request.app.state.pool.connection() as connection:
        with connection.cursor(row_factory=dict_row) as cursor:
            yield cursor


Cursor = Annotated[queries.Cursor, Depends(_cursor, scope="function")]


def _release(request: Request, response: Response, cursor: Cursor) -> str:
    """The served release; data changes only on import, so it makes the ETag."""
    found = queries.current_release(cursor)
    if found is None:
        raise HTTPException(503, "No release is loaded")
    etag = f'W/"{found["name"]}-{int(found["built_at"].timestamp())}"'
    if etag in request.headers.get("if-none-match", ""):
        raise NotModified(etag)
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = CACHE
    name: str = found["name"]
    return name


Release = Annotated[str, Depends(_release, scope="function")]

router = APIRouter(
    prefix=PREFIX,
    responses={429: {"model": models.Error}, 503: {"model": models.Error}},
)


@router.get("/listings", response_model=models.ListingPage, tags=["listings"])
def list_listings(
    release: Release,
    cursor_: Cursor,
    operation: models.Operation | None = None,
    localidad: Annotated[str | None, Query(description="Localidad code")] = None,
    barrio: Annotated[str | None, Query(description="Barrio code")] = None,
    min_price: Annotated[int | None, Query(ge=0, le=10**12)] = None,
    max_price: Annotated[int | None, Query(ge=0, le=10**12)] = None,
    min_area: Annotated[float | None, Query(ge=0, le=100_000)] = None,
    max_area: Annotated[float | None, Query(ge=0, le=100_000)] = None,
    bedrooms: Annotated[int | None, Query(ge=0, le=50)] = None,
    bathrooms: Annotated[int | None, Query(ge=0, le=50)] = None,
    stratum: Annotated[int | None, Query(ge=1, le=6)] = None,
    active: bool | None = None,
    link: Annotated[
        str | None,
        Query(max_length=500, description="A portal's link to an advert, or its code"),
    ] = None,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Any:
    """Listings, ordered by id. Price filters need `operation`."""
    if operation is None and (min_price is not None or max_price is not None):
        raise HTTPException(422, "min_price and max_price need operation")
    filters = {
        "operation": operation,
        "localidad": localidad,
        "barrio": barrio,
        "min_price": min_price,
        "max_price": max_price,
        "min_area": min_area,
        "max_area": max_area,
        "bedrooms": bedrooms,
        "bathrooms": bathrooms,
        "stratum": stratum,
        "active": active,
        "cursor": cursor,
    }
    if link is not None:
        filters["source"], filters["external_id"] = queries.portal_code(link)
    rows = queries.listings(cursor_, filters, limit + 1)
    following = rows[limit - 1]["listing_id"] if len(rows) > limit else None
    return {"release": release, "data": rows[:limit], "next_cursor": following}


@router.get(
    "/listings/{listing_id}",
    response_model=models.ListingResponse,
    responses={404: {"model": models.Error}},
    tags=["listings"],
)
def get_listing(listing_id: UUID, release: Release, cursor: Cursor) -> Any:
    """One listing with its price changes."""
    found = queries.listing(cursor, listing_id)
    if found is None:
        raise HTTPException(404, "No such listing in this release")
    return {"release": release, "data": found}


@router.get("/zones", response_model=models.ZoneCollection, tags=["market"])
def get_zones(
    request: Request,
    response: Response,
    release: Release,
    cursor: Cursor,
    level: models.Level = "localidad",
) -> Any:
    """Zone boundaries with their sale and rent figures, as GeoJSON."""
    if level == "city":
        raise HTTPException(422, "level is localidad or barrio")
    # Large and changed only by an import, so built once per release and level.
    built: dict[tuple[str, str], bytes] = request.app.state.zones
    key = (response.headers["etag"], level)
    if key not in built:
        features = []
        for row in queries.zones(cursor, release, level):
            geometry = row.pop("geometry")
            features.append({"geometry": geometry, "properties": row})
        collection = models.ZoneCollection.model_validate(
            {"release": release, "features": features}
        )
        for old in [k for k in list(built) if k[0] != key[0]]:
            built.pop(old, None)
        built[key] = collection.model_dump_json().encode()
    return Response(
        built[key], media_type="application/json", headers=dict(response.headers)
    )


@router.get("/market", response_model=models.MarketResponse, tags=["market"])
def get_market(
    release: Release,
    cursor: Cursor,
    level: models.Level = "city",
    code: str | None = None,
    operation: models.Operation | None = None,
    stratum: Annotated[int | None, Query(ge=0, le=6)] = None,
) -> Any:
    """Price figures of the current release."""
    rows = queries.market(cursor, release, level, code, operation, stratum)
    return {"release": release, "data": rows}


@router.get("/market/series", response_model=models.MarketResponse, tags=["market"])
def get_series(
    release: Release,
    cursor: Cursor,
    level: models.Level = "city",
    code: str = "bogota",
    operation: models.Operation | None = None,
    stratum: Annotated[int, Query(ge=0, le=6)] = 0,
) -> Any:
    """The figures of one zone, one point per release."""
    rows = queries.market(cursor, None, level, code, operation, stratum)
    return {"release": release, "data": rows}


@router.get("/releases", response_model=models.ReleaseList, tags=["releases"])
def get_releases(request: Request, release: Release, cursor: Cursor) -> Any:
    """Releases and their downloadable files, with checksums."""
    base = request.app.state.settings.files_url
    rows = queries.releases(cursor)
    for row in rows:
        row["files"] = [
            {**file, "url": f"{base}/{row['name']}/{file['name']}"}
            for file in row["files"]
        ]
    return {"release": release, "data": rows}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    contact = (
        f"write to {settings.contact}"
        if settings.contact
        else "contact whoever runs this server"
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with ConnectionPool(
            settings.database_url,
            min_size=1,
            max_size=10,
            timeout=5,
            # A prepared statement would outlive the schema an import replaces.
            kwargs={"prepare_threshold": None},
            check=ConnectionPool.check_connection,
        ) as pool:
            app.state.pool = pool
            yield

    app = FastAPI(
        title="Cuadra API",
        version=version("cuadra"),
        description=DESCRIPTION.format(limit=settings.rate_limit, contact=contact),
        docs_url=f"{PREFIX}/docs",
        openapi_url=f"{PREFIX}/openapi.json",
        redoc_url=None,
        lifespan=lifespan,
        license_info={"name": "CC BY-NC-SA 4.0"},
    )
    app.state.settings = settings
    app.state.zones = {}
    app.include_router(router)

    @app.get(
        "/health",
        response_model=models.Health,
        responses={503: {"model": models.Health}},
    )
    def health(request: Request) -> Any:
        """Healthy when the database answers and holds a release."""
        try:
            with request.app.state.pool.connection(timeout=2) as connection:
                row = connection.execute(
                    "SELECT name FROM api.release WHERE is_current"
                ).fetchone()
        except Exception:
            row = None
        if row is None:
            body = {"status": "unhealthy", "release": None}
            return JSONResponse(body, status_code=503)
        return {"status": "healthy", "release": row[0]}

    @app.exception_handler(NotModified)
    def not_modified(request: Request, error: NotModified) -> Response:
        return Response(
            status_code=304, headers={"ETag": error.etag, "Cache-Control": CACHE}
        )

    @app.exception_handler(UndefinedTable)
    def no_release(request: Request, error: UndefinedTable) -> JSONResponse:
        return JSONResponse({"detail": "No release is loaded"}, status_code=503)

    # The last added runs first.
    app.add_middleware(RequestBodyLimitMiddleware, max_body_size=1024)
    # The default, level 9, costs far more time than it saves bytes.
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
    app.add_middleware(RateLimit, limit=settings.rate_limit, path_prefix=PREFIX)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET"],
        expose_headers=["ETag", "Retry-After", "X-Request-ID"],
    )
    app.add_middleware(RequestId)
    return app
