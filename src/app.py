"""URL shortener Lambda behind Amazon API Gateway (REST API proxy or HTTP API events).

Routes:
    GET  /health  -> 200 {"status": "ok"}
    POST /links   -> 201 {"code": ..., "path": "/<code>"}   body: {"url": "https://..."}
    GET  /{code}  -> 301 redirect to the stored URL, or 404
"""

import base64
import json
import os
import re
import secrets
import time
from urllib.parse import urlparse

import boto3
from botocore.exceptions import ClientError

MAX_URL_LENGTH = 2048
CODE_BYTES = 5  # secrets.token_urlsafe(5) gives a 7-character code
MAX_ATTEMPTS = 3
CODE_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,16}")

_table = None


def get_table():
    """Return the DynamoDB table, created once per Lambda container."""
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return _table


def response(status, body=None, headers=None):
    result = {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", **(headers or {})},
    }
    if body is not None:
        result["body"] = json.dumps(body)
    return result


def is_valid_url(url):
    if not isinstance(url, str) or len(url) > MAX_URL_LENGTH:
        return False
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def read_body(event):
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    return body


def health(_event):
    return response(200, {"status": "ok"})


def create_link(event):
    try:
        payload = json.loads(read_body(event) or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return response(400, {"error": "body must be valid JSON"})

    url = payload.get("url") if isinstance(payload, dict) else None
    if not is_valid_url(url):
        return response(400, {"error": "url must be an http(s) URL of at most 2048 characters"})

    for _ in range(MAX_ATTEMPTS):
        code = secrets.token_urlsafe(CODE_BYTES)
        try:
            get_table().put_item(
                Item={"code": code, "url": url, "created_at": int(time.time())},
                ConditionExpression="attribute_not_exists(code)",
            )
        except ClientError as err:
            if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
                continue  # code already taken, try another one
            raise
        return response(201, {"code": code, "path": f"/{code}"})

    return response(503, {"error": "could not allocate a unique code, please retry"})


def resolve_link(event):
    code = (event.get("pathParameters") or {}).get("code", "")
    if not CODE_PATTERN.fullmatch(code):
        return response(404, {"error": "unknown code"})

    item = get_table().get_item(Key={"code": code}).get("Item")
    if not item:
        return response(404, {"error": "unknown code"})
    return {"statusCode": 301, "headers": {"Location": item["url"]}}


ROUTES = {
    "GET /health": health,
    "POST /links": create_link,
    "GET /{code}": resolve_link,
}


def route_key(event):
    """Return "METHOD /path-template" for REST API proxy and HTTP API events."""
    if "routeKey" in event:  # HTTP API, payload format 2.0
        return event["routeKey"]
    return f"{event.get('httpMethod')} {event.get('resource')}"  # REST API proxy


def handler(event, _context):
    route = ROUTES.get(route_key(event))
    if route is None:
        return response(404, {"error": "not found"})
    return route(event)
