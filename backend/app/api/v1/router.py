from fastapi import APIRouter

from app.api.v1 import (
    assessments,
    auth,
    concepts,
    dashboard,
    documents,
    graph,
    mastery,
    profile,
    questions,
    roadmap,
    root_cause,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(profile.router)
api_router.include_router(documents.router)
api_router.include_router(concepts.router)
api_router.include_router(graph.router)
api_router.include_router(questions.router)
api_router.include_router(assessments.router)
api_router.include_router(mastery.router)
api_router.include_router(root_cause.router)
api_router.include_router(roadmap.router)
api_router.include_router(dashboard.router)
