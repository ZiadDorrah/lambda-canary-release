"""Shift a Lambda alias to a new version in steps, and roll back on errors.

Usage: python scripts/canary.py --function NAME --version 5
"""
import argparse
import json
import signal
import time
from concurrent.futures import ThreadPoolExecutor

STAGES = (5, 25, 100)
BATCH = 20  # requests per round
WORKERS = 5  # new AWS accounts may only allow 10 concurrent executions
MIN_CANARY_HITS = 5  # the split is random, so wait for enough canary answers
MAX_REQUESTS = 600


class CanaryFailed(Exception):
    pass


def set_traffic(client, function, alias, stable, canary, percent):
    """Send `percent` of the alias traffic to canary and the rest to stable."""
    if percent == 100:
        main, weights = canary, {}
    elif percent == 0:
        main, weights = stable, {}
    else:
        main, weights = stable, {canary: percent / 100}
    client.update_alias(
        FunctionName=function,
        Name=alias,
        FunctionVersion=main,
        RoutingConfig={"AdditionalVersionWeights": weights},
    )


def send_request(client, function, alias):
    """Call the alias once. Returns (version that answered, was it healthy)."""
    response = client.invoke(FunctionName=function, Qualifier=alias, Payload=b"{}")
    payload = json.loads(response["Payload"].read() or b"null")
    healthy = (
        "FunctionError" not in response
        and isinstance(payload, dict)
        and payload.get("statusCode") == 200
    )
    return response["ExecutedVersion"], healthy


def check_canary(client, function, alias, canary):
    """Send traffic until the canary answered enough times. One error fails it."""
    total = hits = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        while total < MAX_REQUESTS:
            results = list(
                pool.map(lambda _: send_request(client, function, alias), range(BATCH))
            )
            total += BATCH
            canary_results = [ok for version, ok in results if version == canary]
            hits += len(canary_results)
            errors = canary_results.count(False)
            if errors:
                raise CanaryFailed(f"version {canary} returned {errors} error(s)")
            if hits >= MIN_CANARY_HITS and total >= 100:
                print(f"  healthy: canary answered {hits} of {total} requests", flush=True)
                return
    raise CanaryFailed(f"version {canary} answered only {hits} of {total} requests")


def deploy(client, function, alias, canary, wait_seconds, sleep=time.sleep):
    stable = client.get_alias(FunctionName=function, Name=alias)["FunctionVersion"]
    if stable == canary:
        print(f"Version {canary} is already live, nothing to do.")
        return
    print(f"Stable version: {stable}, canary version: {canary}")
    try:
        for percent in STAGES:
            print(f"Sending {percent}% of traffic to version {canary}", flush=True)
            set_traffic(client, function, alias, stable, canary, percent)
            sleep(wait_seconds)
            check_canary(client, function, alias, canary)
    except BaseException:  # also covers a cancelled workflow
        print(f"Rolling back: 100% of traffic to version {stable}", flush=True)
        set_traffic(client, function, alias, stable, canary, 0)
        raise
    print(f"Done: version {canary} is live for everyone.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--function", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--alias", default="live")
    parser.add_argument("--wait", type=int, default=30, help="seconds per stage")
    args = parser.parse_args()

    import boto3

    # Turn a termination request into an exception so the rollback still runs.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        deploy(boto3.client("lambda"), args.function, args.alias, args.version, args.wait)
    except CanaryFailed as error:
        raise SystemExit(f"Canary failed: {error}")


if __name__ == "__main__":
    main()
