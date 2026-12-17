"""Synthetic prompt text for calibration and benchmarks.

Why prompts must be UNIQUE: llama.cpp reuses the KV cache for a prompt prefix it has already
processed (``cache_prompt``). If every request of a given size carries identical text, repeat
requests skip prefill and report a near-zero time-to-first-token, so measurements look fast for
the wrong reason. (slim-serve's author reports making exactly this mistake.) Each prompt
therefore starts with a seed-derived tag and seed-derived words, so no two seeds share a prefix.

Token counts are approximate (about ``chars_per_token`` characters per token); use the backend's
reported usage for exact figures.
"""

from __future__ import annotations

import random

VOCAB = (
    "river stone window market garden bridge silver winter engine paper candle forest harbor "
    "morning copper ladder pattern signal thunder meadow lantern compass pocket velvet orchard "
    "canyon whistle marble blanket journey harvest tunnel ribbon saddle anchor feather glacier "
    "pepper mirror basket cobweb dragon ember falcon granite hollow island jungle kettle lagoon "
    "mosaic nectar oyster puzzle quartz rocket spiral timber umbrella village walnut yonder zephyr "
    "amber breeze cinder dune echo flint grove haven ivory jasper kernel lumen mantle nimbus onyx "
    "prism quill relic summit tundra vortex willow xenon yarrow zenith beacon cradle drizzle "
    "ember fable gallery horizon inlet junction keystone lattice monsoon nebula outpost pinnacle"
).split()
_AVG_WORD_CHARS = sum(len(w) for w in VOCAB) / len(VOCAB) + 1  # plus the separating space


def unique_prompt(target_tokens: int, seed: object, chars_per_token: float = 4.0) -> str:
    """Deterministic text of about ``target_tokens`` tokens whose prefix is unique to ``seed``."""
    if target_tokens < 1 or chars_per_token <= 0:
        raise ValueError("target_tokens must be >= 1 and chars_per_token > 0")
    rng = random.Random(str(seed))
    n_words = max(2, round(target_tokens * chars_per_token / _AVG_WORD_CHARS))
    tag = f"{rng.getrandbits(32):08x}"
    return " ".join([tag, *(rng.choice(VOCAB) for _ in range(n_words - 1))])
