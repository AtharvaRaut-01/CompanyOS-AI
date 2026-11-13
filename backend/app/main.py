# Import FastAPI to create our backend application.
from fastapi import FastAPI

# Import CORS middleware to allow communication
# between our React frontend and FastAPI backend.
from fastapi.middleware.cors import CORSMiddleware

# Import the chat router containing our chat API endpoint.
from app.routes.chat import router as chat_router
from app.routes.auth import admin_router as admin_user_router
from app.routes.auth import router as auth_router
from app.routes.admin import router as admin_router
from app.routes.documents import router as documents_router
from app.routes.health import router as health_router
from app.routes.rbac import router as rbac_router
from app.middleware.request_size_limit import DocumentRequestSizeLimitMiddleware


# Create the main FastAPI application instance.
app = FastAPI(

    # Name displayed in the automatic API documentation.
    title="CompanyOS AI",

    # Description displayed in the API documentation.
    description="Enterprise AI Assistant API",

    # Version of our backend API.
    version="1.0.0"
)


# Configure Cross-Origin Resource Sharing (CORS).
# This allows our React frontend to communicate with the backend.
app.add_middleware(

    # Specify the middleware responsible for handling CORS.
    CORSMiddleware,

    # Only allow requests from our local React development server.
    allow_origins=["http://localhost:5173"],

    # Allow credentials such as cookies and authorization headers.
    allow_credentials=True,

    # Allow HTTP methods such as GET, POST, PUT and DELETE.
    allow_methods=["*"],

    # Allow all request headers.
    allow_headers=["*"]
)

app.add_middleware(DocumentRequestSizeLimitMiddleware)


# Define a GET endpoint at /health.
# This endpoint checks whether the backend is running.
@app.get("/health")
def health_check():

    # Return a JSON response indicating backend status.
    return {
        "status": "healthy",
        "service": "CompanyOS AI Backend"
    }


# Register all endpoints defined inside the chat router.
# This makes POST /api/chat available in our main application.
app.include_router(chat_router)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(admin_user_router)
app.include_router(admin_router)
app.include_router(rbac_router)
app.include_router(documents_router)
