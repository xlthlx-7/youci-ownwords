"""Local token counts for the exact pair of messages sent to the provider.

Only the *difference* in content is budgeted. Both requests have the same
roles and framing. Never download a vocabulary or transmit text for counting.
"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

FLASH_MODELS = frozenset({"deepseek-flash", "deepseek-v4-flash", "deepseek-v4.1-flash",
                          "deepseek-v4.1-flash-1214", "deepseek-v4-flash-vision-exp"})
FLASH_SHA256 = "c90dfa01249db1be4245780a052ede752e1361c612ac6d08e2bdada7d599476b"


@lru_cache(maxsize=1)
def flash_tokenizer():
    from tokenizers import Tokenizer

    data = Path(__file__).with_name("token_data").joinpath("deepseek_flash.json").read_bytes()
    if sha256(data).hexdigest() != FLASH_SHA256:
        raise ValueError("Unexpected tokenizer data")
    return Tokenizer.from_buffer(data)


def count_messages(model: str, messages: list[dict]) -> int:
    if model.strip().lower() not in FLASH_MODELS:
        raise ValueError("No verified offline tokenizer for this model")
    encoder = flash_tokenizer()
    return sum(len(encoder.encode(m["content"], add_special_tokens=False).ids) for m in messages)
