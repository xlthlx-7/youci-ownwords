"""Request-scoped dependencies shared by application routers."""
from fastapi import Request


def db_session(request: Request):
    with request.app.state.session_factory() as db:
        yield db
