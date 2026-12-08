import base64
import json

import pytest
from botocore.exceptions import ClientError

import app


class FakeTable:
    """In-memory stand-in for the DynamoDB table used by the handler."""

    def __init__(self):
        self.items = {}

    def put_item(self, Item, ConditionExpression=None):
        if ConditionExpression and Item["code"] in self.items:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "exists"}},
                "PutItem",
            )
        self.items[Item["code"]] = Item

    def get_item(self, Key):
        item = self.items.get(Key["code"])
        return {"Item": item} if item else {}


@pytest.fixture
def table(monkeypatch):
    fake = FakeTable()
    monkeypatch.setattr(app, "_table", fake)
    return fake


def make_event(route_key, body=None, code=None, base64_body=False):
    event = {"routeKey": route_key}
    if body is not None:
        raw = body if isinstance(body, str) else json.dumps(body)
        if base64_body:
            raw = base64.b64encode(raw.encode()).decode()
        event["body"] = raw
        event["isBase64Encoded"] = base64_body
    if code is not None:
        event["pathParameters"] = {"code": code}
    return event


def test_health():
    result = app.handler(make_event("GET /health"), None)
    assert result["statusCode"] == 200
    assert json.loads(result["body"]) == {"status": "ok"}


def test_create_then_resolve(table):
    created = app.handler(make_event("POST /links", {"url": "https://example.com/page"}), None)
    assert created["statusCode"] == 201
    code = json.loads(created["body"])["code"]
    assert table.items[code]["url"] == "https://example.com/page"

    resolved = app.handler(make_event("GET /{code}", code=code), None)
    assert resolved["statusCode"] == 301
    assert resolved["headers"]["Location"] == "https://example.com/page"


def test_create_accepts_base64_body(table):
    event = make_event("POST /links", {"url": "http://example.com"}, base64_body=True)
    assert app.handler(event, None)["statusCode"] == 201


@pytest.mark.parametrize(
    "body",
    [
        {"url": "ftp://example.com"},
        {"url": "not a url"},
        {"url": "https://"},
        {"url": "https://example.com/" + "a" * 2048},
        {"url": 42},
        {},
        ["https://example.com"],
    ],
)
def test_create_rejects_invalid_urls(table, body):
    result = app.handler(make_event("POST /links", body), None)
    assert result["statusCode"] == 400
    assert table.items == {}


def test_create_rejects_invalid_json(table):
    result = app.handler(make_event("POST /links", "{not json"), None)
    assert result["statusCode"] == 400


def test_create_retries_on_code_collision(table, monkeypatch):
    table.items["taken01"] = {"code": "taken01", "url": "https://old.example"}
    codes = iter(["taken01", "fresh01"])
    monkeypatch.setattr(app.secrets, "token_urlsafe", lambda _n: next(codes))

    result = app.handler(make_event("POST /links", {"url": "https://new.example"}), None)

    assert result["statusCode"] == 201
    assert json.loads(result["body"])["code"] == "fresh01"
    assert table.items["taken01"]["url"] == "https://old.example"  # not overwritten


def test_create_gives_up_after_max_attempts(table, monkeypatch):
    table.items["taken01"] = {"code": "taken01", "url": "https://old.example"}
    monkeypatch.setattr(app.secrets, "token_urlsafe", lambda _n: "taken01")

    result = app.handler(make_event("POST /links", {"url": "https://new.example"}), None)
    assert result["statusCode"] == 503


@pytest.mark.parametrize("code", ["unknown1", "../etc", "a" * 17, ""])
def test_resolve_unknown_or_malformed_code(table, code):
    result = app.handler(make_event("GET /{code}", code=code), None)
    assert result["statusCode"] == 404


def test_unknown_route():
    result = app.handler(make_event("DELETE /links"), None)
    assert result["statusCode"] == 404


def test_rest_api_proxy_events(table):
    """The REST API proxy sends httpMethod + resource instead of routeKey."""
    health = app.handler({"httpMethod": "GET", "resource": "/health"}, None)
    assert health["statusCode"] == 200

    created = app.handler(
        {
            "httpMethod": "POST",
            "resource": "/links",
            "body": json.dumps({"url": "https://example.com"}),
            "isBase64Encoded": False,
        },
        None,
    )
    code = json.loads(created["body"])["code"]

    resolved = app.handler(
        {"httpMethod": "GET", "resource": "/{code}", "pathParameters": {"code": code}}, None
    )
    assert resolved["statusCode"] == 301
    assert resolved["headers"]["Location"] == "https://example.com"
