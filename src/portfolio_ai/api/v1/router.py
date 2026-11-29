"""Version 1 of the product API, mounted at /api/v1.

Each feature has its own router module; this file only assembles them.
"""

from fastapi import APIRouter

from portfolio_ai.api.v1 import admin_candidates, admin_documents, chat

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(chat.router)
api_v1_router.include_router(admin_candidates.router)
api_v1_router.include_router(admin_documents.router)
