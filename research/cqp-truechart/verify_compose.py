"""Source-safe check of the real pinned truenas/apps 2.3.18 rendered Compose."""
import sys
import yaml

def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ('enabled', 'disabled'):
        raise SystemExit('Usage: verify_compose.py enabled|disabled PATH')
    mode, path = sys.argv[1:]
    with open(path, encoding='utf-8') as f:
        data = yaml.safe_load(f)
    services = data['services']
    if list(services) != ['bitmagnet-concept-explorer']:
        raise SystemExit('unexpected service identity in rendered Compose')
    svc = services['bitmagnet-concept-explorer']
    env = svc.get('environment') or {}
    if isinstance(env, list):
        env = dict(pair.split('=',1) for pair in env)
    if not isinstance(env, dict):
        raise SystemExit('unexpected rendered environment format')
    if env.get('BCE_AUTH_USER') != 'fixture-user':
        raise SystemExit('existing authentication lost')
    # The renderer must never silently publish private CQP to the host.
    if svc.get('ports'):
        raise SystemExit('CQP rendered an unapproved published host port')
    keys=('BCE_CQP_LOCAL_SEARCH_ENABLED','BCE_CQP_PRIVATE_UI_BASE_URL')
    if mode == 'disabled':
        if any(k in env for k in keys):
            raise SystemExit('default-off CQP unexpectedly active')
    else:
        if env.get(keys[0]) != 'true' or env.get(keys[1]) != 'https://bce.local/':
            raise SystemExit('enabled private CQP environment absent or altered')
        if env.get('BCE_BITMAGNET_GRAPHQL') != 'http://172.18.0.44:3333/graphql':
            raise SystemExit('CQP Bitmagnet endpoint lost')
    print('PASS: pinned TrueNAS renderer ', mode, ' private CQP env and no published port')

if __name__ == '__main__': main()
