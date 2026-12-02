from contextlib import asynccontextmanager
from fastapi import FastAPI
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from routers import auth, cards, collections, currencies, converted_currencies, decks, export, admin, settings, telemetry, wishlist, showroom, scanner, trades, webhook_credentials, webhook_inbound, locations
from limiter import limiter
from services.price_refresh import start_scheduler as start_price_scheduler
from services.telemetry import start_scheduler as start_telemetry_scheduler
from services.trade_recovery import recover_processing_trades_on_startup
import logging

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    recover_processing_trades_on_startup()
    start_price_scheduler()
    start_telemetry_scheduler()
    yield


app = FastAPI(title="OpenMTG", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.include_router(auth.router)
app.include_router(cards.router)
app.include_router(currencies.router)
app.include_router(converted_currencies.router)
app.include_router(collections.router)
app.include_router(decks.router)
app.include_router(export.router)
app.include_router(admin.router)
app.include_router(settings.router)
app.include_router(telemetry.router)
app.include_router(wishlist.router)
app.include_router(scanner.router)

# Feature-gated routers, answers 403 while the feature is switched off.
app.include_router(showroom.status_router)
app.include_router(showroom.router)
app.include_router(trades.status_router)
app.include_router(trades.router)
app.include_router(webhook_credentials.status_router)
app.include_router(webhook_credentials.router)
app.include_router(webhook_inbound.router)
app.include_router(locations.status_router)
app.include_router(locations.router)

@app.get("/health")
def health():
    return {"status": "ok"}
