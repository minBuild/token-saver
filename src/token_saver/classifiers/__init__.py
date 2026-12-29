"""Classifiers turn a prompt into :class:`~token_saver.signals.Signals`.

* :class:`JevClassifier` asks Jev, TypeSafe's System One model (the real thing).
* :class:`SystemOneClassifier` asks any other System One server, such as a local clef-flash.
* :class:`HeuristicClassifier` is an offline, dependency-free fallback.
* :class:`FixtureClassifier` replays recorded Jev responses for tests and offline benchmarks.
"""

from token_saver.classifiers.base import Classifier, ClassifierError
from token_saver.classifiers.fixture import FixtureClassifier, FixtureStore, fixture_key
from token_saver.classifiers.heuristic import HeuristicClassifier
from token_saver.classifiers.jev import JevClassifier
from token_saver.classifiers.system_one import SystemOneClassifier

__all__ = [
    "Classifier",
    "ClassifierError",
    "FixtureClassifier",
    "FixtureStore",
    "HeuristicClassifier",
    "JevClassifier",
    "SystemOneClassifier",
    "fixture_key",
]
