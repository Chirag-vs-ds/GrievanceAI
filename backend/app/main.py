
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from .routes.prediction import router as prediction_router
from .routes.analytics import router as analytics_router
from .routes.admin_auth import router as admin_auth_router
from .routes.activity import router as activity_router

app = FastAPI(
    title="GrievanceAI API",
    description="AI-powered citizen grievance classification and routing system",
    version="2.0.0"
)

# Allow the local Next.js app to call the API from a browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type"],
    allow_credentials=True,
)


@app.middleware("http")
async def protect_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    # Default validation errors can echo credentials or malformed request bodies.
    return JSONResponse({"detail": "Invalid request. Check the required fields."}, status_code=422)


@app.exception_handler(SQLAlchemyError)
async def unavailable(request: Request, exc: SQLAlchemyError):
    return JSONResponse({"detail": "Service temporarily unavailable."}, status_code=503)


@app.get("/")
def home():
    return {
        "message": "Welcome to GrievanceAI API",
        "status": "Running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }


app.include_router(prediction_router)
app.include_router(analytics_router)
app.include_router(admin_auth_router)
app.include_router(activity_router)
