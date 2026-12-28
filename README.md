# Lambda Canary Release

Release a new AWS Lambda version to **5%** of users, then **25%**, then **100%**.
If the new version returns an error, all traffic goes back to the old version automatically.

```text
git push ─► tests ─► publish version ─► 5% ─► 25% ─► 100%
                                         │      │      │
                                         └──────┴──────┴─► error? back to the old version
```

## How it works

Users call a Lambda **alias** named `live`. The alias can split traffic between two versions,
so no load balancer or server is needed.

At each stage, [`scripts/canary.py`](scripts/canary.py):

1. Changes the traffic split on the alias.
2. Waits 30 seconds.
3. Sends at least 100 requests and checks every answer from the new version.
4. Moves to the next stage, or rolls back on the first error.

## Results

A real release on AWS, from version 3 to version 4. While the workflow ran, a loop called
the same public URL about every half second. The image is drawn from 300 of those responses:

![Responses change from v3, to a mix of v3 and v4, to only v4](docs/canary-rollout.png)

The workflow log of the same release:

```text
Stable version: 3, canary version: 4
Sending 5% of traffic to version 4
  healthy: canary answered 5 of 100 requests
Sending 25% of traffic to version 4
  healthy: canary answered 15 of 100 requests
Sending 100% of traffic to version 4
  healthy: canary answered 100 of 100 requests
Done: version 4 is live for everyone.
```

The split is random per request, so the counts vary around 5% and 25%.
The AWS stack was deleted after the demo, so the URL no longer works.

## Files

| File | Purpose |
|---|---|
| `src/index.py` | The API. It returns the version that answered |
| `scripts/canary.py` | Traffic stages, health check and rollback |
| `tests/` | Unit tests. They need no AWS account |
| `infra/setup.yml` | One-time AWS setup (CloudFormation) |
| `.github/workflows/canary.yml` | Runs the tests, then the canary |

## Setup (once)

You need the AWS CLI, signed in, and the GitHub CLI. Run these in Bash from this folder.
The deploy job is skipped until the last command is done.

```bash
REPO=ZiadDorrah/lambda-canary-release
SUBJECT="$(gh api repos/$REPO/actions/oidc/customization/sub --jq .sub_claim_prefix):ref:refs/heads/master"

aws cloudformation deploy --region eu-north-1 --stack-name lambda-canary-release \
  --template-file infra/setup.yml --capabilities CAPABILITY_IAM \
  --parameter-overrides "GitHubSubject=$SUBJECT"

ROLE=$(aws cloudformation describe-stacks --region eu-north-1 --stack-name lambda-canary-release \
  --query "Stacks[0].Outputs[?OutputKey=='DeployRoleArn'].OutputValue" --output text)
gh variable set AWS_ROLE_ARN --repo $REPO --body "$ROLE"
```

If the account already has the GitHub OIDC provider, add `CreateOidcProvider=false`
to `--parameter-overrides`.

GitHub signs in to AWS with OIDC, so no access keys are stored. The role only works
for the `master` branch of this repository.

## Try it

Start the first release:

```bash
gh workflow run canary.yml --repo ZiadDorrah/lambda-canary-release
```

While it runs, call the public URL and watch the versions change:

```bash
URL=$(aws cloudformation describe-stacks --region eu-north-1 --stack-name lambda-canary-release \
  --query "Stacks[0].Outputs[?OutputKey=='LiveUrl'].OutputValue" --output text)
for i in $(seq 40); do curl -s "$URL"; echo; done
```

**See a rollback:** put this at the top of `handler` in `src/index.py`, then commit and push.
The bug only appears on AWS, so the unit tests pass and the canary has to catch it.

```python
import os

if os.environ.get("AWS_EXECUTION_ENV"):
    raise RuntimeError("bug")
```

The run fails at 5% and the old version keeps serving everyone.

## Run the tests

```bash
python -m unittest discover -s tests -v
```

## Clean up

```bash
gh variable delete AWS_ROLE_ARN --repo ZiadDorrah/lambda-canary-release
aws cloudformation delete-stack --region eu-north-1 --stack-name lambda-canary-release
```

The URL is public while the stack exists, so delete the stack when you finish.
