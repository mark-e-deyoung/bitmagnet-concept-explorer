"""Require actual Docker health independently of HTTP liveness; retain probe logs."""
import argparse
import json
from pathlib import Path
import subprocess
import time


def health_state(observation):
    if observation.get('running') is not True:
        raise ValueError('container is not running')
    config = observation.get('healthcheck') or {}
    if config.get('Test') != ['CMD', '/bce', '-healthcheck']:
        raise ValueError('runtime native healthcheck missing or overridden')
    status = (observation.get('health') or {}).get('Status')
    if status not in ('starting', 'healthy', 'unhealthy'):
        raise ValueError('Docker health status is absent or unknown')
    if status == 'unhealthy':
        raise ValueError('Docker reports unhealthy')
    return status


def wait_for_health(container, evidence, seconds=120):
    deadline = time.monotonic() + seconds
    template = ('{"running":{{json .State.Running}},'
                '"healthcheck":{{json .Config.Healthcheck}},'
                '"health":{{json .State.Health}}}')
    while True:
        observation = json.loads(subprocess.check_output(
            ['docker', 'inspect', '--format', template, container], timeout=10))
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(json.dumps(observation, indent=2) + '\n', encoding='utf-8')
        if health_state(observation) == 'healthy':
            return observation
        if time.monotonic() >= deadline:
            raise ValueError('Docker health remained starting until the deadline')
        time.sleep(min(1, max(0, deadline - time.monotonic())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--container', required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    wait_for_health(args.container, args.evidence)
    print('Docker native healthcheck observed healthy; HTTP liveness is checked separately')


if __name__ == '__main__':
    main()
