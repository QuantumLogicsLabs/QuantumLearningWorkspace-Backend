from datetime import datetime, time, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

import main
from auth_utils import create_access_token
from web.backend.database import InMemoryCollection
from main import app


def make_collection(name, documents):
    collection = InMemoryCollection(name)
    collection.documents = documents
    return collection


@pytest.mark.asyncio
async def test_analytics_dashboard_aggregates_user_results(monkeypatch):
    user_id = "analytics@example.com"
    today = datetime.now(timezone.utc).date()
    today_event = datetime.combine(today, time(hour=12), tzinfo=timezone.utc)
    yesterday_event = today_event - timedelta(days=1)

    quizzes = make_collection("analytics_quiz_results", [
        {
            "user_id": user_id,
            "topic": "Physics",
            "is_correct": True,
            "date_taken": today_event,
        },
        {
            "user_id": user_id,
            "topic": "Physics",
            "is_correct": False,
            "date_taken": today_event + timedelta(minutes=1),
        },
        {
            "user_id": user_id,
            "topic": "Math",
            "is_correct": True,
            "date_taken": yesterday_event,
        },
        {
            "user_id": "another@example.com",
            "topic": "Physics",
            "is_correct": True,
            "date_taken": today_event,
        },
    ])
    reviews = make_collection("analytics_flashcard_reviews", [
        {
            "user_id": user_id,
            "flashcard_id": "physics-1",
            "topic": "Physics",
            "status": "still_learning",
            "date_reviewed": yesterday_event,
        },
        {
            "user_id": user_id,
            "flashcard_id": "physics-1",
            "topic": "Physics",
            "status": "known",
            "date_reviewed": today_event,
        },
        {
            "user_id": user_id,
            "flashcard_id": "physics-2",
            "topic": "Physics",
            "status": "still_learning",
            "date_reviewed": today_event,
        },
        {
            "user_id": user_id,
            "flashcard_id": "math-1",
            "topic": "Math",
            "status": "known",
            "date_reviewed": today_event,
        },
        {
            "user_id": "another@example.com",
            "flashcard_id": "other-1",
            "topic": "Physics",
            "status": "known",
            "date_reviewed": today_event,
        },
    ])
    uploads = make_collection("analytics_uploads", [])
    chats = make_collection("analytics_chat_history", [])

    monkeypatch.setattr(main, "get_quiz_results_collection", lambda: quizzes)
    monkeypatch.setattr(main, "get_flashcard_reviews_collection", lambda: reviews)
    monkeypatch.setattr(main, "get_uploads_collection", lambda: uploads)
    monkeypatch.setattr(main, "get_chat_history_collection", lambda: chats)

    token = create_access_token(user_id)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get(
            "/analytics/dashboard?tz=UTC",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 200
    data = response.json()
    assert data["streak_days"] == 2
    assert data["streak_active_today"] is True
    assert data["summary"] == {
        "questions_answered": 3,
        "overall_accuracy_percent": 67,
    }
    assert data["quiz_scores_over_time"] == [
        {
            "date": yesterday_event.date().isoformat(),
            "score_percent": 100,
            "correct": 1,
            "total": 1,
        },
        {
            "date": today_event.date().isoformat(),
            "score_percent": 50,
            "correct": 1,
            "total": 2,
        },
    ]
    assert data["flashcard_status"] == {
        "known": 2,
        "still_learning": 1,
        "total": 3,
    }
    assert data["topic_accuracy"] == [
        {"topic": "Physics", "correct": 1, "total": 2, "accuracy_percent": 50},
        {"topic": "Math", "correct": 1, "total": 1, "accuracy_percent": 100},
    ]
    assert data["weakest_topics"][0]["topic"] == "Physics"
    assert data["weakest_topics"][0]["mastery_percent"] == 50
