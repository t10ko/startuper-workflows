"""Code-packet builder: function-level context packets for builders and reviewers."""

from agentic_workflows.code_packet.cli import render_packet, run
from agentic_workflows.code_packet.packet import Packet, Section, fit
from agentic_workflows.code_packet.python_source import SourceFile, Symbol
from agentic_workflows.code_packet.spec_quotes import cited_sections

__all__ = [
    "Packet",
    "Section",
    "SourceFile",
    "Symbol",
    "cited_sections",
    "fit",
    "render_packet",
    "run",
]
