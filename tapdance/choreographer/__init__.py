"""Part 1, the creative part: listen to a song and write tap scripts.

    analysis    - listening: tempo, beats, 8-count phrases, sections, energy
    vocabulary  - the tap steps and their rhythmic patterns
    composer    - builds a routine per level from the analysis and the steps
    sheet       - the printable Markdown dance sheet of a script
"""

from .analysis import MusicAnalysis, Section, analyze
from .composer import LEVELS, choreograph, count_label
from .sheet import to_markdown

__all__ = ["LEVELS", "MusicAnalysis", "Section", "analyze", "choreograph", "count_label", "to_markdown"]
