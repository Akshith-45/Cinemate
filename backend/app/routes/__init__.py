"""Blueprint registration for the CineMate API."""

from __future__ import annotations

from flask import Flask

from app.routes.achievement_routes import achievement_bp
from app.routes.activity_routes import activity_bp
from app.routes.admin_routes import admin_bp, reports_bp
from app.routes.assistant_routes import assistant_bp
from app.routes.auth_routes import auth_bp
from app.routes.chat_routes import chat_bp
from app.routes.collection_routes import collection_bp
from app.routes.community_routes import community_bp
from app.routes.feedback_routes import feedback_bp
from app.routes.gist_routes import gist_bp
from app.routes.health_routes import health_bp
from app.routes.movie_routes import catalog_bp, movie_bp, people_bp, tv_bp
from app.routes.notification_routes import notification_bp
from app.routes.preference_routes import preference_bp
from app.routes.quiz_routes import quiz_bp
from app.routes.recommendation_routes import recommendation_bp
from app.routes.review_comment_routes import review_comment_bp
from app.routes.review_routes import review_bp
from app.routes.social_routes import social_bp
from app.routes.user_routes import user_bp
from app.routes.wrapped_routes import wrapped_bp


def register_blueprints(app: Flask) -> None:
    """Register all API blueprints on the Flask application."""
    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(social_bp)
    app.register_blueprint(notification_bp)
    app.register_blueprint(collection_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(assistant_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(movie_bp)
    app.register_blueprint(tv_bp)
    app.register_blueprint(people_bp)
    app.register_blueprint(catalog_bp)
    app.register_blueprint(activity_bp)
    app.register_blueprint(preference_bp)
    app.register_blueprint(recommendation_bp)
    app.register_blueprint(feedback_bp)
    app.register_blueprint(gist_bp)
    app.register_blueprint(wrapped_bp)
    app.register_blueprint(achievement_bp)
    app.register_blueprint(quiz_bp)
    app.register_blueprint(review_bp)
    app.register_blueprint(review_comment_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(community_bp)
