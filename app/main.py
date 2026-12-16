import os
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from app.access import NOT_PERMITTED
from app.consultations import NOT_SCHEDULED
from app.csrf import CROSS_ORIGIN, INVALID_TOKEN, csrf_protect
from app.metrics import RequestMetrics, serve_metrics
from app.models import AppointmentStatus
from app.routes import (
    appointment_pages,
    appointments,
    auth,
    consultation_pages,
    doctor_pages,
    doctors,
    health,
    pages,
    patient_pages,
    patients,
    record_pages,
    staff,
    staff_pages,
)
from app.routes.appointments import NOT_YOUR_APPOINTMENT
from app.routes.patients import NOT_YOUR_PATIENT
from app.templating import render, wants_html

# Title and message of the browser error page for each API detail text, so that the
# title states the actual reason instead of a generic one for every status code.
PAGE_ERRORS = {
    NOT_PERMITTED: ("Access denied", "Your role does not have access to this page."),
    INVALID_TOKEN: (
        "Form expired",
        "The form has expired. Go back, reload the page and try again.",
    ),
    CROSS_ORIGIN: ("Request refused", "The request came from another site and was refused."),
    NOT_YOUR_PATIENT: (
        "Access denied",
        "You can open only the records of patients who have an appointment with you.",
    ),
    NOT_YOUR_APPOINTMENT: (
        "Access denied",
        "You can record consultations only for your own appointments.",
    ),
    NOT_SCHEDULED[AppointmentStatus.COMPLETED]: (
        "Consultation already recorded",
        NOT_SCHEDULED[AppointmentStatus.COMPLETED],
    ),
    NOT_SCHEDULED[AppointmentStatus.CANCELLED]: (
        "Appointment cancelled",
        NOT_SCHEDULED[AppointmentStatus.CANCELLED],
    ),
    "Not Found": ("Page not found", "This page does not exist."),
}
GENERIC_ERROR_TITLE = "Something went wrong"
LOGIN_NOTICE = "Please log in to continue."

STATIC_PREFIX = "/static/"
# Interactive API documentation, served only in development (#225).
API_DOC_URLS = {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}


def api_docs_enabled() -> bool:
    """The API documentation lists every endpoint; it is only needed while developing."""
    return os.environ.get("APP_ENV") == "development"


async def do_not_store_responses(request: Request, call_next) -> Response:
    """Pages and API responses may contain account data, so browsers must not keep a copy:
    otherwise the Back button shows a page of an ended session (#222). Static files may
    still be cached."""
    response = await call_next(request)
    if not request.url.path.startswith(STATIC_PREFIX):
        response.headers["Cache-Control"] = "no-store"
    return response


async def page_errors(request: Request, exc: StarletteHTTPException) -> Response:
    """Browsers receive pages for errors; API clients keep the JSON responses."""
    if not wants_html(request):
        return await http_exception_handler(request, exc)
    if exc.status_code == 401:
        return render(request, "login.html", {"notice": LOGIN_NOTICE}, status_code=401)
    title, message = PAGE_ERRORS.get(exc.detail, (GENERIC_ERROR_TITLE, exc.detail))
    return render(
        request,
        "error.html",
        {"title": title, "message": message},
        account=getattr(request.state, "account", None),
        status_code=exc.status_code,
    )


def create_app() -> FastAPI:
    doc_urls = API_DOC_URLS if api_docs_enabled() else dict.fromkeys(API_DOC_URLS)
    # CSRF protection applies to every route; safe methods pass through unchecked.
    application = FastAPI(
        title="Hospital Management",
        dependencies=[Depends(csrf_protect)],
        lifespan=serve_metrics,
        **doc_urls,
    )
    application.mount(
        "/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static"
    )
    application.include_router(health.router)
    application.include_router(auth.router)
    application.include_router(pages.router)
    application.include_router(patient_pages.router)
    application.include_router(doctor_pages.router)
    application.include_router(staff_pages.router)
    application.include_router(appointment_pages.router)
    application.include_router(record_pages.router)
    application.include_router(consultation_pages.router)
    application.include_router(patients.router)
    application.include_router(doctors.router)
    application.include_router(staff.router)
    application.include_router(appointments.router)
    application.middleware("http")(do_not_store_responses)
    # Added last, so it is the outermost middleware and times the whole request (US-26).
    application.add_middleware(RequestMetrics)
    application.add_exception_handler(StarletteHTTPException, page_errors)
    return application


app = create_app()
