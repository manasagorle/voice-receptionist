"""FastAPI application entrypoint."""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import appointment, doctor, webhook, vapi_tools

app = FastAPI(
    title="Sakra World Hospital — Voice Receptionist Backend",
    description=(
        "Tool-calling backend for the Vapi voice agent. Real doctor/department "
        "data from Sakra World Hospital, Bangalore (sourced 2026-06-21)."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tool calls come from Vapi's servers; tighten if needed
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """
    Catch-all so transient issues (e.g. a momentary DB connection-pool
    exhaustion under a concurrency burst -- observed during load testing)
    return a clean, agent-readable JSON error instead of a crashed
    connection. The agent's fallback_prompt.txt instructs it to apologize
    and redirect to the main line if this happens twice in a row.
    """
    return JSONResponse(
        status_code=503,
        content={"detail": "Temporarily unable to process this request. Please try again."},
    )


app.include_router(appointment.router, prefix="/api", tags=["appointments"])
app.include_router(doctor.router, prefix="/api", tags=["doctors"])
app.include_router(vapi_tools.router, prefix="/api", tags=["vapi-tools"])

@app.get("/")
def root():
    return {"status": "ok", "service": "sakra-voice-receptionist-backend"}


@app.get("/health")
def health():
    return {"status": "healthy"}
