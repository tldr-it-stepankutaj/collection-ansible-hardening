# Releasing tldrit.hardening

## Before the first public release

1. Sign in to [Ansible Galaxy](https://galaxy.ansible.com/) and confirm publish access to the tldrit namespace. If the namespace differs, update galaxy.yml, the playbook, tests and documentation together.
2. Add the public repository, documentation and issue tracker URLs to galaxy.yml once available. Check the author credits and MIT license.
3. Set up a Galaxy API token in a private Ansible configuration outside the repository. Follow the [distribution guide](https://docs.ansible.com/projects/ansible/latest/dev_guide/developing_collections_distributing.html). Never commit a token or add it to the artifact.

## Build and test

Use an isolated Python environment. Run these commands from the source directory.

```sh
python -m pip install ansible-core distlib
python tests/check.py
sh tests/package.sh
```

The package check builds in a temporary directory, inspects the archive, installs it with its dependencies and syntax-checks the packaged playbook. It needs access to Galaxy. The GitHub Actions workflow runs the same checks and has no publishing step.

Test the installed role on disposable Debian and Enterprise Linux systems. Verify a second run, fresh SSH access, firewall persistence, service configuration and recovery. Update CHANGELOG.md and set a new semantic version in galaxy.yml for each release. Replace the example version below when preparing subsequent releases.

```sh
mkdir -p dist
ansible-galaxy collection build --output-path dist
tar -tzf dist/tldrit-hardening-0.1.0.tar.gz
```

The manifest only includes selected public files. Inspect the archive for local settings, credentials and unexpected paths. Tag the tested revision in version control.

## Publish and verify

Run the following only when ready to make the artifact public. Use the private configuration for Galaxy authentication.

```sh
ansible-galaxy collection publish dist/tldrit-hardening-0.1.0.tar.gz
```

Check the Galaxy import result. From a clean environment, install and verify the release.

```sh
ansible-galaxy collection install tldrit.hardening:0.1.0
ansible-galaxy collection list tldrit.hardening
ansible-playbook -i inventory.yml tldrit.hardening.harden --syntax-check
```

Publication on Galaxy makes the collection independently installable. Inclusion in the Ansible community package follows a separate [community review process](https://docs.ansible.com/projects/ansible/latest/community/steering/community_steering_committee.html).
