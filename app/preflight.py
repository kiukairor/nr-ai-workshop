"""Optional check, before or instead of starting everything:

    docker compose run --rm --no-deps web python preflight.py

Tells you in plain words whether the licence key looks right, whether this machine can
reach New Relic, and whether New Relic accepts the key: once the way the two New Relic
agents send data (web, agent), once the way OpenTelemetry does (orchestrator).
"""

import asyncio
import sys

import newrelic.agent

import nrcheck


def main() -> int:
    problem = nrcheck.key_problem()
    if problem:
        print(f"[ FAIL ] licence key: {problem}")
        return 1
    print(f"[  ok  ] licence key: right shape, {nrcheck.region()} region")

    host = nrcheck.collector_host()
    if not asyncio.run(nrcheck.reachable(host)):
        print(f"[ FAIL ] network: cannot reach {host} on port 443. A VPN, proxy or firewall is probably blocking it.")
        return 1
    print(f"[  ok  ] network: {host} is reachable")

    newrelic.agent.register_application(timeout=20)
    settings = newrelic.agent.application_settings()
    if settings is None:
        print("[ FAIL ] New Relic did not accept the key. Copy the INGEST - LICENSE key again, all 40 characters.")
        return 1
    print(f"[  ok  ] New Relic accepted the key (account {settings.account_id})")
    newrelic.agent.shutdown_agent(timeout=5)

    problem = nrcheck.otlp_problem()
    if problem:
        print(f"[ FAIL ] OpenTelemetry (the orchestrator): {problem}")
        return 1
    print(f"[  ok  ] OpenTelemetry: {nrcheck.otlp_endpoint()} accepted the key. You are ready: docker compose up -d --wait")
    return 0


if __name__ == "__main__":
    sys.exit(main())
