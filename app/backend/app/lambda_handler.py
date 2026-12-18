"""AWS Lambda entry point for the API (API Gateway HTTP API -> Mangum -> FastAPI)."""

from mangum import Mangum

from .config import get_settings
from .main import create_app

settings = get_settings()
if settings.auth_mode != "cognito":
    # Dev auth trusts a plain header; it must never be reachable from the internet.
    raise RuntimeError("The Lambda API requires AUTH_MODE=cognito")

app = create_app(settings)
handler = Mangum(app, lifespan="off")
