"""Token counting with tiktoken.

Models read text as *tokens* (common word pieces), not characters: limits and
prices are expressed in tokens. Chunk sizes are therefore measured in tokens.

We use tiktoken's ``o200k_base`` encoding as a neutral, fast counter. The
embedding model (Voyage) uses its own tokenizer, so counts differ slightly;
that's fine because our chunks (<= 400 tokens) are far below the model's
32,000-token limit per text.

Note: tiktoken downloads the encoding file on first use and caches it.
"""

from functools import lru_cache

import tiktoken

ENCODING_NAME = "o200k_base"


@lru_cache(maxsize=1)
def _encoding() -> tiktoken.Encoding:
    return tiktoken.get_encoding(ENCODING_NAME)


def encode(text: str) -> list[int]:
    # disallowed_special=() treats strings like "<|endoftext|>" as plain text.
    # By default tiktoken *raises* on them, so an uploaded document containing
    # that string could otherwise crash ingestion (untrusted input, §7.4).
    return _encoding().encode(text, disallowed_special=())


def decode(tokens: list[int]) -> str:
    return _encoding().decode(tokens)


def count_tokens(text: str) -> int:
    return len(encode(text))
