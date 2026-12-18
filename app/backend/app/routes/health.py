from fastapi import APIRouter

from ..models import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness/readiness check for Docker, Kubernetes and load balancers. No auth."""
    return HealthResponse()
