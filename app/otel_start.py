"""Start a command under OpenTelemetry, sending to New Relic with the same licence key.

    python otel_start.py uvicorn orchestrator:app --host 0.0.0.0 --port 8000

OpenTelemetry does not know New Relic's regions: the OTLP endpoint has to match the
account. A New Relic agent reads the region from the licence key (EU keys start with
"eu01x"); this does the same for OTLP, so the key stays the only thing to fill in.
Everything else about the OpenTelemetry side is plain OTEL_* environment variables in
docker-compose.yml.
"""

import os
import sys

import nrcheck


def main() -> None:
    problem = nrcheck.key_problem()
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or (None if problem else nrcheck.otlp_endpoint())
    if not problem and not endpoint:
        problem = ("Cannot tell the New Relic region from this licence key, so the orchestrator does not know where to send its "
                   "OpenTelemetry data. Add OTEL_EXPORTER_OTLP_ENDPOINT=<your region's OTLP endpoint> to the .env file.")
    if problem:
        # Say it in one sentence and start anyway, without exporting: the page stays
        # usable and repeats the sentence, and the trace still passes through.
        print(f"orchestrator: NOT reporting to New Relic. {problem}", flush=True)
        os.environ["ORCHESTRATOR_PROBLEM"] = problem
        for signal in ("TRACES", "METRICS", "LOGS"):
            os.environ[f"OTEL_{signal}_EXPORTER"] = "none"
    else:
        os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = endpoint
        os.environ["OTEL_EXPORTER_OTLP_HEADERS"] = f"api-key={nrcheck.license_key()}"
        print(f"orchestrator: OpenTelemetry -> {endpoint} ({nrcheck.region()} region), service {os.getenv('OTEL_SERVICE_NAME', '?')}", flush=True)
    os.execvp("opentelemetry-instrument", ["opentelemetry-instrument", *sys.argv[1:]])


if __name__ == "__main__":
    main()
