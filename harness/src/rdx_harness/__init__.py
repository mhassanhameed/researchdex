"""rdx-harness: the one interface every experiment implements (blueprint 3.4).

The harness runs inside the sandbox, in the same process as untrusted experiment code, so nothing
it reports is trusted by the control plane. It exists to give experiments a uniform shape and
to print telemetry as `@@rdx {json}` lines on stdout, so the sandbox needs no network.
"""

from rdx_harness.context import RunContext
from rdx_harness.protocol import Experiment, Fidelity

__version__ = "0.1.0"
TELEMETRY_VERSION = 1

__all__ = ["TELEMETRY_VERSION", "Experiment", "Fidelity", "RunContext", "__version__"]
