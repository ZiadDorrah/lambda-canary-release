"""A tiny API that tells you which Lambda version answered."""
import json


def handler(event, context):
    body = {
        "message": "Hello from the canary demo",
        "version": f"v{context.function_version}",
    }
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body),
    }
