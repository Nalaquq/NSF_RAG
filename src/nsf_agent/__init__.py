"""NSF CIVIC GIS Assistant: a local RAG agent for Nalaquq's GIS technicians.

Modules: config (settings), extract (files -> text), ingest (context/ -> Parquet vector DB),
store (vector search), agent (prompt assembly + tool-calling loop), server (OpenAI-compatible API
for Open WebUI). Architecture: src/docs/architecture.md.
"""
__version__ = "0.4.0"
