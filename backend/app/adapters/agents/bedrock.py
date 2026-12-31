"""Shared Amazon Bedrock clients.

LangChain's Bedrock classes look up AWS credentials as soon as they are created, so an expired
`aws login` session would stop the backend from starting. A boto3 client looks them up only when
it signs a request, so we build the clients here and pass them in: a credentials problem then
shows up as a classified error on the chat or indexing call that needed them.
"""

import os
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config

# Adaptive retries back off on ThrottlingException; Bedrock's per-model quotas are tight.
_CONFIG = Config(retries={"max_attempts": 5, "mode": "adaptive"})


def use_api_key(key: str) -> None:
    """Make the platform's Bedrock API key visible to boto3, which only reads it from the process
    environment. Process-wide, so never call it with a customer's key. A real environment variable
    wins. Call it before the first client is built."""
    if key:
        os.environ.setdefault("AWS_BEARER_TOKEN_BEDROCK", key)


@lru_cache(maxsize=8)
def runtime_client(region: str | None) -> Any:
    """bedrock-runtime (Converse, InvokeModel). Thread-safe, so one per region is shared."""
    return boto3.client("bedrock-runtime", region_name=region, config=_CONFIG)


@lru_cache(maxsize=8)
def control_client(region: str | None) -> Any:
    """bedrock (control plane); ChatBedrockConverse wants one for model metadata."""
    return boto3.client("bedrock", region_name=region, config=_CONFIG)
