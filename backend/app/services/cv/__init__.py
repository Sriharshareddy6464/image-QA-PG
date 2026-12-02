"""Local, independently testable computer-vision modules.

Heavy dependencies are optional and imported lazily. A missing model or
dependency produces an "unavailable" section in the evidence instead of
failing the whole asset, which keeps batch processing resilient.
"""
