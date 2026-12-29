"""Classify prompts with any server that speaks the System One API, such as a local clef-flash."""

from __future__ import annotations

import os

from typesafe_sdk import TypeSafeClient, TypeSafeError
from typesafe_sdk.constants import BASE_URL_ENV, DEFAULT_MODEL_ENV

from token_saver.classifiers.base import ClassifierError
from token_saver.classifiers.fixture import FixtureStore
from token_saver.classifiers.jev import JevClassifier, model_from_env

#: The first call after a local server starts has to load the model, which took 63 seconds for
#: clef-flash on the machine the README reports on. Later calls took about 0.3 seconds.
LOCAL_TIMEOUT_SECONDS = 120.0

#: The SDK insists on a key and a local server ignores it. A real key is never sent.
PLACEHOLDER_KEY = "not-needed"


class SystemOneClassifier(JevClassifier):
    """Ask the token-saver question set of a System One server that needs no API key.

    ``base_url`` and ``model`` fall back to ``TYPESAFE_BASE_URL`` and ``TYPESAFE_DEFAULT_MODEL``.
    Both are required: without them the request would go to TypeSafe, which is exactly what a
    local classifier is meant to avoid. Results are reported under the model's own name.
    """

    def __init__(
        self,
        client: TypeSafeClient | None = None,
        *,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float = LOCAL_TIMEOUT_SECONDS,
        store: FixtureStore | None = None,
    ) -> None:
        model = model or model_from_env()
        if model is None:
            raise ClassifierError(
                f"the system-one classifier needs a model: pass --model or set {DEFAULT_MODEL_ENV}"
            )
        owns_client = client is None
        if client is None:
            base_url = base_url or os.environ.get(BASE_URL_ENV, "").strip() or None
            if base_url is None:
                raise ClassifierError(
                    "the system-one classifier needs a server: pass --base-url or set "
                    f"{BASE_URL_ENV}"
                )
            try:
                client = TypeSafeClient(
                    api_key=PLACEHOLDER_KEY, base_url=base_url, model=model, timeout=timeout
                )
            except TypeSafeError as exc:
                raise ClassifierError(str(exc)) from exc
        super().__init__(client, model=model, store=store)
        self._owns_client = owns_client
        self.name = self.label = model
