import pytest

from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.seed import seed_benchmark_data


@pytest.fixture()
def app():
    application = create_app(TestingConfig)
    with application.app_context():
        db.create_all()
        seed_benchmark_data(reset=False)
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def login_as(client, username: str, password: str = "Demo@123"):
    return client.post(
        "/login",
        data={"username": username, "password": password},
        follow_redirects=False,
    )
