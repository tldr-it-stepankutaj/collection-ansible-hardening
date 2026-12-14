# tldrit.hardening

This Ansible role manages Linux accounts, SSH access, updates, auditing, host firewalls and selected network services. It draws on [How to Secure Your Linux Server The Blue Team Way](https://medium.com/@cyber-ninjaaa/how-to-secure-your-linux-server-the-blue-team-way-03f89ec1fcb2).

Start with [the example inventory](inventory.example.yml). The [role defaults](roles/linux_hardening/defaults/main.yml) list every switch. Automatic updates and the empty-password check are enabled by default. SSH restrictions, firewall management and application profiles are opt-in. Turning a switch off stops further management and leaves deployed settings in place.

## Install the collection

Version 0.1.0 is in preparation. To try the collection from a source checkout, install ansible-core and distlib in a virtual environment and build the local archive.

```sh
python -m pip install ansible-core distlib
mkdir -p dist
ansible-galaxy collection build --output-path dist
ansible-galaxy collection install dist/tldrit-hardening-0.1.0.tar.gz
```

The installer resolves ansible.posix and community.general from Galaxy. After preparing inventory.yml as described below, use the bundled playbook with `ansible-playbook -i inventory.yml tldrit.hardening.harden --limit web01 --check --diff -K`. You can also use the role in your own playbook.

```yaml
---
- name: Harden Linux hosts
  hosts: linux
  become: true
  serial: 1
  any_errors_fatal: true
  roles:
    - tldrit.hardening.linux_hardening
```

To run directly from the source checkout, skip the build and follow the first deployment instructions below. The root harden.yml uses the local role. The playbook in playbooks/ uses the installed collection.

## Target platforms

The playbook uses Ansible facts to select the platform. It runs on one host at a time and stops on failure. Hosts need systemd, OpenSSH and Python 3.

| Target | Packages | Updates | Automatic firewall choice | SSH unit |
| --- | --- | --- | --- | --- |
| Debian 12+, Ubuntu 22.04+ | APT | unattended-upgrades | UFW | ssh |
| RHEL, Oracle Linux, AlmaLinux and Rocky Linux 9 and 10 | DNF | dnf-automatic | firewalld | sshd |

Use the system Python with python3-dnf on Enterprise Linux. Enable repositories that publish security advisories. Fail2ban may require EPEL or an equivalent repository for fail2ban and fail2ban-systemd. The role leaves repository selection and SELinux mode unchanged. Enterprise Linux 8 is outside the target range.

## First deployment

Use a test host with console access. On the controller, install Ansible with ansible-core 2.17 or newer and compatible collections.

```sh
ansible-galaxy collection install -r requirements.yml
cp inventory.example.yml inventory.yml
```

Edit inventory.yml. Set the address, an existing administrator with working sudo, and the paths to public keys on the controller. Remove the sample deploy account if unused. Keep private keys out of inventory. Use group_vars/linux.yml for shared settings and host_vars/web01.yml for overrides. With the default Ansible merge behavior, a host-level hardening_users replaces the entire group dictionary.

```sh
ansible-playbook -i inventory.yml harden.yml --syntax-check
ansible-playbook -i inventory.yml harden.yml --limit web01 --check --diff -K
ansible-playbook -i inventory.yml harden.yml --limit web01 -K
```

Omit -K for passwordless sudo. Check mode skips key changes for newly created accounts, some service configuration before package installation, and live validation of application changes. Apply SSH, firewall and application changes in separate runs so you can test each change.

## Accounts

Each key in hardening_users names a local account. The role creates missing accounts and leaves passwords unset. Set a password securely, for example with `sudo passwd admin`, before relying on password-based sudo. Removing an account from inventory leaves the account, keys and sudo grant in place. Its SSH exceptions disappear the next time the role manages SSH.

| Account option | Behavior |
| --- | --- |
| authorized_keys | Adds public keys while preserving unrelated keys. Supply one public key per entry without leading options. |
| remove_keys | Revokes specific keys. For administrator rotation, add and test a new key first. Revoke the old key in a separate run with hardening_ssh disabled. |
| sudo | true grants full sudo with password verification. false removes only the role's grant. Omit to preserve the current grant. Check group memberships and other sudoers entries separately. |
| max_days | Positive password lifetime in days. Omit to preserve the current value. |
| password_login | Defaults to false. Set true to allow SSH password authentication where other policies permit it. |
| forwarding | Defaults to false. Set true to allow forwarding subject to the server's other restrictions. |
| tty | Defaults to true. Setting false denies terminal allocation. Remote commands can still run. |

The last three options apply when hardening_ssh is enabled.

## SSH rollout and recovery

Keep your existing session open. In a separate terminal, test a new key-only connection without multiplexing and confirm that sudo prints 0.

```sh
ssh -o ControlPath=none -o IdentitiesOnly=yes -o PreferredAuthentications=publickey -i ~/.ssh/id_ed25519 admin@192.0.2.10
sudo -v
sudo id -u
```

Review existing Match blocks, Include files and MFA requirements. Set ansible_user and hardening_verified_admin to the verified administrator, enable hardening_ssh and repeat the dry run and deployment. The role checks the login name and inventory keys. Only a separate login test confirms that the intended key works.

The role backs up sshd_config, appends a managed block, validates with sshd -t and reloads ssh or sshd. It disables root login, empty passwords and keyboard-interactive authentication, including MFA that uses that method. Password authentication is disabled for unlisted accounts and managed accounts without an exception. The SSH port stays unchanged.

[OpenSSH Match precedence](https://man.openbsd.org/sshd_config#Match) allows earlier matching settings to take priority. Before closing your original session, repeat the login test and inspect effective settings with the real client address.

```sh
sudo sshd -T -C user=admin,host=client,addr=192.0.2.20 | grep -E 'passwordauthentication|kbdinteractiveauthentication|pubkeyauthentication|permittty|disableforwarding'
sudo sshd -T -C user=root,host=client,addr=192.0.2.20 | grep permitrootlogin
```

If access fails, restore the Ansible backup of /etc/ssh/sshd_config from the original session. Run `sudo sshd -t && sudo systemctl reload ssh` on Debian or Ubuntu. Use `sudo sshd -t && sudo systemctl reload sshd` on Enterprise Linux.

## System settings

| Switch | Effect |
| --- | --- |
| hardening_check_empty_passwords | Stops on empty local passwords. Reports account names only. |
| hardening_auto_updates | Enables daily updates from configured unattended-upgrades origins or selects security updates and starts the [DNF installation timer](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/managing_software_with_the_dnf_tool/automating-software-updates-in-rhel). |
| hardening_remove_packages | Defaults to an empty list. Review package dependencies before removal. |
| hardening_auditd | Watches passwd, shadow and group changes. Run `sudo ausearch -k identity` to inspect events. |
| hardening_fail2ban | Reads the system journal and bans an address for an hour after five SSH failures in ten minutes. Verify the ban action against your active firewall. |

## Firewall selection

```yaml
hardening_firewall: true
hardening_firewall_backend: nftables
hardening_tcp_ports: [80, 443]
hardening_udp_ports: []
```

The role allows the current server-side SSH port plus the listed ports from all sources within the managed rules. Check any existing source restrictions first. Include all required management, monitoring and application ports. Application profiles never open ports automatically.

| Backend | Behavior |
| --- | --- |
| auto | Selects UFW on Debian and Ubuntu or firewalld on Enterprise Linux. The older hardening_ufw switch still enables the Debian default. |
| ufw | Adds allow rules and sets the default incoming policy to deny. Inspect with `sudo ufw status verbose`. UFW must be available from enabled repositories. |
| firewalld | Requires hardening_firewalld_zone on either family. Adds permanent rules and applies them immediately when running. Preserves existing services and zone targets, including ACCEPT. |
| nftables | Replaces the role's inet linux_hardening table atomically. Filters IPv4 and IPv6 input with a default drop policy. Other tables can still reject allowed traffic. |
| iptables | Uses iptables-restore and ip6tables-restore with --noflush. Rebuilds the LH_INPUT chain and appends its jump to INPUT if missing. Earlier rules can take precedence. Requires iptables on Debian or iptables-nft on Enterprise Linux. Prefer nftables where the compatibility package is unavailable or deprecated. |

For firewalld, verify the SSH interface and source zone using `sudo firewall-cmd --get-active-zones` and `sudo firewall-cmd --zone=public --list-all`, replacing public as needed. Check NetworkManager and permanent zone assignments before initial activation. See the [firewalld module documentation](https://docs.ansible.com/projects/ansible/latest/collections/ansible/posix/firewalld_module.html).

UFW and firewalld retain old allow rules when you remove ports from inventory. The other backends rebuild their managed rules, allowing loopback, established and related traffic, ICMP, DHCP replies and configured ports. They leave forwarded and outgoing traffic alone. Review container port publishing separately. The role persists these rules with linux-hardening-iptables.service or linux-hardening-nftables.service. Stopping a oneshot unit leaves the kernel rules in place.

Use a console for backend migrations. The role checks for known competing firewall services and active UFW. It cannot detect every custom rule loader. Inspect and migrate existing policies before switching. Test a new SSH session, all intended services and reboot persistence.

## Application profiles

Enable only profiles for installed, running services with standard package layouts. Choose one mail transfer agent. The role backs up edited files, checks the assembled configuration where a validator is available and restores the affected file on validation or activation failure. Earlier successful changes remain in place. Review service logs and test real clients after deployment.

| Switch | Changes and prerequisites |
| --- | --- |
| hardening_apache | Limits version details, disables signatures and TRACE, and removes X-Powered-By when mod_headers is loaded. Uses apache2ctl or httpd to check syntax. |
| hardening_nginx | Hides version details and upstream X-Powered-By headers, and disables directory indexes. Requires conf.d/*.conf in the http context. Duplicate directives can fail nginx -t. |
| hardening_postfix | Disables VRFY and requires HELO. hardening_postfix_tls_auth_only defaults to true. Check STARTTLS before enabling it. Uses postfix check. |
| hardening_sendmail | Preserves the existing PrivacyOptions flags and adds novrfy and noexpn. Requires one active PrivacyOptions line in /etc/mail/sendmail.cf. Tests with sendmail -bt. Regenerating the file from sendmail.mc can overwrite this change. |
| hardening_dovecot | Sets a TLS 1.2 minimum. hardening_dovecot_require_tls defaults to true and requires working certificates. Checks with doveconf -n. |
| hardening_mysql | Targets MySQL 8 with mysqld --validate-config. Disables LOCAL INFILE and symbolic links. Enable hardening_mysql_require_tls only after confirming secure client connections. MariaDB uses different validation and is outside this profile. |
| hardening_postgresql | Uses the local postgres account and psql on hardening_postgresql_port (5432). Enables disconnect logging and sets the minimum TLS version for SSL connections. hardening_postgresql_scram defaults to true and affects newly set passwords. Checks pg_file_settings before reload. Existing passwords, TLS enablement and pg_hba.conf remain unchanged. |
| hardening_redis | Enables protected mode and binds to loopback only. Remote clients will lose access on restart. Adjust hardening_redis_config and hardening_redis_service for nonstandard installations. This profile has no offline Redis parser. |

MySQL and Redis changes take effect at the next restart. Set hardening_mysql_restart or hardening_redis_restart to true during the run that changes the configuration to restart immediately. Otherwise schedule the restart separately. Other profiles reload on change. Removing a switch leaves the existing configuration intact.

## Verification

Run `python3 tests/check.py` with PyYAML, Jinja2, ssh-keygen and sshd. The offline checks use a temporary host key, render the firewall scripts, inspect service settings and optionally test the Apache include with a locally configured httpd. They do not execute Linux firewall commands or deploy services.

On a disposable Linux host, run the playbook twice with identical inputs. Check the second run for unexpected changes, inspect effective service settings, verify client connections and confirm the firewall after reboot.

## Project information

Created by [Stepan Kutaj](AUTHORS.md). Contact [info@tldr-it.com](mailto:info@tldr-it.com) or visit [tldr-it.com](https://tldr-it.com).

Distributed under the [MIT License](LICENSE).
See the [changelog](CHANGELOG.md). The source repository also contains RELEASING.md for maintainers.
