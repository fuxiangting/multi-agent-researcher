"""Concrete agents.

Research chain: planner -> searcher workers -> writer.
Software chain: architect -> coder -> reviewer -> tuner (reviewer may loop back).
"""

from .architect_agent import ArchitectAgent
from .coder_agent import CoderAgent
from .reader_agent import ReaderAgent
from .reviewer_agent import ReviewerAgent
from .searcher_agent import SearcherAgent
from .solo_agent import SoloResearchAgent
from .tuner_agent import TunerAgent
from .writer_agent import WriterAgent

__all__ = [
    "ArchitectAgent",
    "CoderAgent",
    "ReaderAgent",
    "ReviewerAgent",
    "SearcherAgent",
    "SoloResearchAgent",
    "TunerAgent",
    "WriterAgent",
]
