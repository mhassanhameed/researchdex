"""Errors shared by the pipeline and execution steps."""


class LeaseLostError(Exception):
    """Another worker took over this step. Its work counts; ours must stop quietly."""
