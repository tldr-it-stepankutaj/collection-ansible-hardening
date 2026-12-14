"""Offline checks. No system configuration is modified."""
from pathlib import Path
import subprocess
import tempfile
import shutil
import re

import jinja2
import yaml

root = Path(__file__).resolve().parents[1]
role = root / 'roles/linux_hardening'
env = jinja2.Environment(undefined=jinja2.StrictUndefined, trim_blocks=True)
env.tests['match'] = lambda value, pattern: re.match(pattern, value)
env.filters['difference'] = lambda a, b: list(set(a) - set(b))
env.filters['split'] = str.split
env.filters['intersect'] = lambda a, b: list(set(a) & set(b))
env.filters['type_debug'] = lambda v: type(v).__name__


def check_strings(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in ('that', 'when', 'failed_when'):
                for expr in child if isinstance(child, list) else [child]:
                    env.parse('{{ ' + expr + ' }}')
            check_strings(child)
    elif isinstance(value, list):
        for child in value:
            check_strings(child)
    elif isinstance(value, str):
        env.parse(value)


for path in [*role.rglob('*.yml'), *root.glob('*.yml')]:
    check_strings(yaml.safe_load(path.read_text()))

checks = yaml.safe_load((role / 'tasks/main.yml').read_text())[1]['ansible.builtin.assert']['that']


def valid(name, policy):
    return all(env.compile_expression(expr)(item=dict(key=name, value=policy)) for expr in checks)


assert valid('alice', dict(authorized_keys=['ssh-ed25519 AAAA test'], sudo=True))
assert not valid('root', {})
assert not valid('alice', dict(authorized_keys=['ssh-ed25519 AAAA test'], remove_keys=['ssh-ed25519 AAAA']))
assert not valid('bad\nMatch all', {})
assert not valid('alice', dict(password_login='false'))
assert not valid('alice', dict(authorized_keys=['ssh-ed25519 AAAA\nother']))
assert not valid('alice', dict(sudoo=True))

users = dict(alice={}, deploy=dict(tty=False), legacy=dict(password_login=True, forwarding=True))
template = env.from_string((role / 'templates/ssh.j2').read_text())
with tempfile.TemporaryDirectory() as directory:
    host = Path(directory) / 'key'
    config = Path(directory) / 'sshd_config'
    config.write_text('PasswordAuthentication yes\nPermitRootLogin yes\n' +
                      template.render(hardening_users=users))
    subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', host], check=True)
    for name in ['root', 'alice', 'deploy', 'legacy', 'unmanaged']:
        result = subprocess.check_output([
            shutil.which('sshd') or '/usr/sbin/sshd', '-T', '-h', host, '-f', config,
            '-C', f'user={name},host=localhost,addr=127.0.0.1'
        ], text=True).lower()
        settings = dict(line.split(' ', 1) for line in result.splitlines() if ' ' in line)
        assert settings['passwordauthentication'] == ('yes' if name == 'legacy' else 'no')
        assert settings['kbdinteractiveauthentication'] == 'no'
        assert settings['pubkeyauthentication'] == 'yes'
        assert settings['permitemptypasswords'] == 'no'
        if name == 'root':
            assert settings['permitrootlogin'] == 'no'
        if name in users:
            assert settings['permittty'] == ('no' if name == 'deploy' else 'yes')
            assert settings['disableforwarding'] == ('no' if name == 'legacy' else 'yes')
print('YAML, Jinja, account validation and five SSH policies passed')


def read_role(name):
    return yaml.safe_load((role / name).read_text())


def evaluate(value, context):
    return env.compile_expression(value[2:-2].strip())(**context)


env.filters['dict2items'] = lambda d: [dict(key=k, value=v) for k, v in d.items()]
defaults = read_role('defaults/main.yml')
variables = read_role('vars/main.yml')
preflight = read_role('tasks/main.yml')[0]['ansible.builtin.assert']['that']
system = read_role('tasks/system.yml')
packages = system[0]['ansible.builtin.set_fact']['hardening_packages']
handler = read_role('handlers/main.yml')[0]['ansible.builtin.service']['name']
firewall_task = system[-1]['block'][2]['ansible.builtin.include_tasks']


def passes(ctx):
    return all(env.compile_expression(expr)(**ctx) for expr in preflight)


for distro in ['Debian', 'Ubuntu', 'RedHat', 'OracleLinux', 'AlmaLinux', 'Rocky']:
    rpm = distro not in ('Debian', 'Ubuntu')
    family = 'RedHat' if rpm else 'Debian'
    for version in (['9', '10'] if rpm else ['12' if distro == 'Debian' else '22']):
        facts = dict(distribution=distro, distribution_major_version=version,
                     os_family=family, service_mgr='systemd')
        ctx = dict(**defaults, **variables, ansible_facts=facts)
        ctx['hardening_platform'] = evaluate(variables['hardening_platform'], ctx)
        ctx['hardening_firewall'] = evaluate(defaults['hardening_firewall'], ctx)
        ctx['hardening_backend'] = evaluate(variables['hardening_backend'], ctx)
        ctx['hardening_firewall_packages'] = {
            k: [env.from_string(name).render(**ctx) for name in names]
            for k, names in variables['hardening_firewall_packages'].items()
        }
        assert passes(ctx) and not ctx['hardening_firewall']
        assert evaluate(handler, ctx) == ('sshd' if rpm else 'ssh')
        assert evaluate(packages, ctx) == (['dnf-automatic'] if rpm else ['unattended-upgrades'])
        ctx.update(hardening_firewall=True, hardening_auditd=True, hardening_fail2ban=True)
        assert passes(ctx) == (not rpm)
        ctx.update(hardening_firewalld_zone='public', hardening_users={'admin': {'sudo': True}})
        assert passes(ctx)
        expected = (['dnf-automatic', 'audit', 'firewalld', 'python3-firewall', 'fail2ban-systemd']
                    if rpm else ['unattended-upgrades', 'auditd', 'ufw', 'python3-systemd'])
        assert set(evaluate(packages, ctx)) == set(expected + ['sudo', 'fail2ban'])
        assert env.from_string(firewall_task).render(**ctx) == ('firewalld.yml' if rpm else 'ufw.yml')
        assert ('ansible.builtin.dnf' if rpm else 'ansible.builtin.apt') in read_role(f'tasks/{family}.yml')[0]
        for backend in ('ufw', 'firewalld', 'iptables', 'nftables', 'unknown'):
            ctx['hardening_firewall_backend'] = backend
            ctx['hardening_backend'] = evaluate(variables['hardening_backend'], ctx)
            if backend == 'unknown':
                assert not passes(ctx)
                continue
            assert passes(ctx)
            assert ctx['hardening_backend'] == backend
            expected_task = backend if backend in ('ufw', 'firewalld') else 'packet_filter'
            assert env.from_string(firewall_task).render(**ctx) == expected_task + '.yml'
            assert (role / 'tasks' / (expected_task + '.yml')).exists()
            pkg = 'iptables-nft' if rpm and backend == 'iptables' else backend
            assert pkg in evaluate(packages, ctx)
        ctx.update(hardening_firewall_backend='auto', hardening_backend=ctx['hardening_platform']['firewall'])
        assert not passes(dict(ctx, hardening_postfix=True, hardening_sendmail=True))
        if rpm:
            facts['distribution_major_version'] = '8'
            assert not passes(ctx)
print('Platform selection, package lists, SSH services and firewall checks passed for six distributions')

for backend in ['nftables', 'iptables']:
    source = (role / 'templates' / (backend + '.sh.j2')).read_text()
    for ports in ([], [53, 123]):
        ctx = dict(hardening_connection=dict(stdout='192.0.2.1 5555 192.0.2.2 2222'),
                   hardening_tcp_ports=[443, 2222], hardening_udp_ports=ports)
        for key in ['hardening_allowed_tcp', 'hardening_allowed_udp']:
            ctx[key] = evaluate(variables[key], ctx)
        script = env.from_string(source).render(**ctx)
        subprocess.run(['/bin/sh', '-n'], input=script, text=True, check=True)
        assert script.count('2222') == (1 if backend == 'nftables' else 2)
        assert '443' in script and ('123' in script) == bool(ports)
        assert 'flush ruleset' not in script
        # Run only against stub executables, with no system commands on PATH.
        with tempfile.TemporaryDirectory() as mock:
            for binary in ['iptables', 'ip6tables', 'iptables-restore', 'ip6tables-restore', 'nft']:
                tool = Path(mock) / binary
                tool.write_text('#!/bin/sh\necho "${0##*/} $*"\nwhile read -r line; do :; done\n')
                tool.chmod(0o700)
            safe = script.replace('PATH=/usr/sbin:/usr/bin:/sbin:/bin', f'PATH="{mock}"')
            assert '/usr/sbin' not in safe and 'PATH=' in safe
            run = subprocess.run(['/bin/sh', '-c', safe, 'filter', '--check'],
                                 input='', text=True, capture_output=True, check=True)
            calls = run.stdout.splitlines()
            if backend == 'nftables':
                assert calls == ['nft -c -f -']
            else:
                assert len(calls) == 2 and all('--test' in call for call in calls)
        if backend == 'iptables':
            assert script.count('--noflush') == 2 and 'ip6tables-restore' in script
        else:
            assert 'table inet linux_hardening' in script and 'policy drop' in script

profiles = variables['hardening_profiles']
assert len(profiles) == 8
for app, profile in profiles.items():
    assert defaults['hardening_' + app] is False
    for debian in (False, True):
        ctx = dict(defaults, hardening_debian=debian, hardening_privacy_flags=['novrfy', 'noexpn'],
                   hardening_pg_config=dict(stdout='/etc/postgresql/postgresql.conf'))
        assert env.from_string(profile['path']).render(**ctx).startswith('/')
        settings = env.from_string(profile['settings']).render(**ctx)
        assert settings.strip() and '{{' not in settings
        if app == 'apache' and shutil.which('httpd'):
            with tempfile.TemporaryDirectory() as directory:
                config = Path(directory) / 'apache.conf'
                config.write_text(settings)
                # Parse the include with the local Apache installation if configured.
                probe = subprocess.run(['httpd', '-t'], capture_output=True)
                if probe.returncode == 0:
                    subprocess.run(['httpd', '-t', '-c', 'Include ' + str(config)], check=True)
        if app == 'mysql':
            assert 'local_infile = OFF' in settings and 'require_secure_transport' not in settings
            ctx['hardening_mysql_require_tls'] = True
            assert 'require_secure_transport = ON' in env.from_string(profile['settings']).render(**ctx)
print('Four firewall choices, shell syntax and eight application profiles passed')
