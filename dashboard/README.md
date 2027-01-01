# DaDa DoT Dashboard · public offline demo

This is a self-contained, read-only browser demonstration inspired by the project's research dashboard. It does **not** contain the private operational dashboard or the live data pipeline. All displayed values are synthetic, normalized sample values and example counts. They are not actual prices, trades, assessments, histories, or financial results.

## Run locally

Requires Python 3.10+ and a modern browser. No packages or API credentials are required.

```sh
cd dashboard
python3 -B server.py
```

Open `http://127.0.0.1:8080/`. Navigate between the four fixed synthetic samples with Previous/Next/Reset. The status banner remains offline. A simple `/healthz` endpoint reports the demo mode, not the health of any brokerage or live feed. Stop with Ctrl+C.

From the same directory run the tests:

```sh
python3 -B -m unittest -v
```

## Portable Linux/VPS deployment

The demo defaults to loopback-only access and deliberately has no internet listener, account integration, persistent state or control endpoint. Copy or clone the **public** project files to your own server under a directory you control. Do not copy private environment variables, archives, SSH keys, market histories, private databases or credentials.

The included `deploy/dada-dot-demo.service` is an example of a systemd unit. An administrator may adapt its path and dedicated unprivileged user/group to the server after reviewing it. In this example, the public repository is under `/opt/dada-dot` and the user/group is `dada-demo` (create the unprivileged account yourself). Ensure the service user has read-only access to the project, Python is installed, and port 8080 is unused. Then an administrator can install the reviewed unit:

```sh
sudo install -m 0644 dashboard/deploy/dada-dot-demo.service /etc/systemd/system/dada-dot-demo.service
sudo systemctl daemon-reload
sudo systemctl enable --now dada-dot-demo.service
sudo systemctl status dada-dot-demo.service
curl --fail http://127.0.0.1:8080/healthz
```

For personal remote viewing use an authorized SSH tunnel from your computer (replace placeholders with your own connection):

```sh
ssh -N -L 8080:127.0.0.1:8080 USER@SERVER
```

Open `http://127.0.0.1:8080/` on your own browser. The service unit does not deploy itself; the server remains bound only to its own loopback address. Do not expose this minimal development server directly to the internet. To publish a public website, serve only the four files under `web/` with your own HTTPS-capable, hardened static host (or GitHub Pages from this directory; the viewer uses relative asset URLs). A static publication does not include `/healthz`. There is no need to run or expose the Python service in that case.

## Privacy and security

No external scripts, frameworks, trackers or remote API calls; the sole frontend fetch loads the bundled fixture on the same origin. The local demo server allows only a fixed set of GET/HEAD resources, suppresses request logs, and rejects write methods. Server headers add a restrictive Content Security Policy, no-sniff and no-referrer. The static viewer also has a restrictive meta policy. This is intentionally a small demonstration service, not a production-hardened multi-user SaaS; reverse proxy/TLS, rate limiting, access control and maintenance are the deployer's responsibility. It never accepts user commands, trading instructions, login or account details.

All displayed data is deterministic and contains no personal data. No live monitoring, actual brokerage access, model inference, or order execution is included. The unit is a template, not an installed or validated live deployment on a remote VPS.

## Clean-machine rebuild and recovery

This public package supports reinstalling the **offline demo** on a fresh Windows PC or Linux/VPS; it does not restore the former private operational environment.

1. On a clean machine install Git and Python 3.10+ using your OS's trusted package manager or official installers. Confirm `git --version` and `python3 --version` (on Windows, `py -3 --version`).
2. Clone your reviewed, published public repository into a new workspace using its verified GitHub clone URL. Do not copy a previous machine's SSH, OAuth, or broker credential stores.

   ```sh
   git clone PUBLIC_REPOSITORY_CLONE_URL dada-dot
   cd dada-dot/dashboard
   python3 -B -m unittest -v
   python3 -B server.py
   ```

   On Windows PowerShell, substitute `py -3 -B -m unittest -v` and `py -3 -B server.py`. Open the loopback address in your browser and verify that the banner says **OFFLINE / SYNTHETIC**.
3. For an unattended Linux/VPS demo, use the reviewed systemd template above with a new dedicated service account and a fresh, owner-controlled SSH setup. Test the local service before configuring any remote viewing. For a public static view, publish only the four files in `web/`.
4. The former private system's data history, service state, logs, knowledge journals, tokens and credentials are intentionally absent from GitHub. Their survival after reinstall is unknown. A future private restoration, if separately authorized, must begin with independently verified owner backups or a new configuration, fresh credentials, and renewed access approvals. Never infer that past account data is still available, and never treat synthetic demo samples as restored observations.

These instructions are for an offline research demonstration only. They neither reconstruct the prior live pipeline nor connect to a real trading account.
