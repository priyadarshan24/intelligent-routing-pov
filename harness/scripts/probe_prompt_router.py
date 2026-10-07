"""Probe which models Bedrock accepts in a custom prompt router (evidence for the PoV).

Run 2026-10-07, us-east-1: every current Claude pair was rejected with
"Prompt routing is not supported for the specified model identifier", while the same
request with Nova Lite/Pro succeeded (control router created, then deleted).
Usage: uv run python scripts/probe_prompt_router.py
"""

import os

import boto3
from botocore.exceptions import ClientError

REGION, ACCOUNT = "us-east-1", os.environ["AWS_ACCOUNT_ID"]  # your AWS account ID
bedrock = boto3.client("bedrock", region_name=REGION)
fm = lambda m: f"arn:aws:bedrock:{REGION}::foundation-model/{m}"
ip = lambda p: f"arn:aws:bedrock:{REGION}:{ACCOUNT}:inference-profile/{p}"

def attempt(label, name, cheap_arn, strong_arn):
    try:
        r = bedrock.create_prompt_router(
            promptRouterName=name, description="Sahaj routing PoV evaluation router",
            models=[{"modelArn": cheap_arn}, {"modelArn": strong_arn}],
            fallbackModel={"modelArn": cheap_arn},
            routingCriteria={"responseQualityDifference": 10})
        print(f"CREATED  {label}: {r['promptRouterArn']}")
        return r["promptRouterArn"]
    except ClientError as e:
        print(f"REJECTED {label}: {e.response['Error']['Message']}")

attempt("Claude Haiku4.5<->Sonnet5.5 (foundation-model ARNs)", "pov-h45-s55-fm",
        fm("anthropic.claude-haiku-4-5-20251001-v1:0"), fm("anthropic.claude-sonnet-5-5"))
attempt("Claude Haiku4.5<->Sonnet4.5 (foundation-model ARNs)", "pov-h45-s45-fm",
        fm("anthropic.claude-haiku-4-5-20251001-v1:0"), fm("anthropic.claude-sonnet-4-5-20250929-v1:0"))
control = attempt("CONTROL Nova Lite<->Pro (inference-profile ARNs)", "pov-control-nova",
                  ip("us.amazon.nova-lite-v1:0"), ip("us.amazon.nova-pro-v1:0"))
if control:
    bedrock.delete_prompt_router(promptRouterArn=control)
    print("deleted control router")
attempt("Claude Haiku4.5<->Sonnet5.5 (inference-profile ARNs)", "pov-h45-s55-ip",
        ip("us.anthropic.claude-haiku-4-5-20251001-v1:0"), ip("us.anthropic.claude-sonnet-5-5"))
attempt("Claude Haiku4.5<->Sonnet4.5 (inference-profile ARNs)", "pov-h45-s45-ip",
        ip("us.anthropic.claude-haiku-4-5-20251001-v1:0"), ip("us.anthropic.claude-sonnet-4-5-20250929-v1:0"))
