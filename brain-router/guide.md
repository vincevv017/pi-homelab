# Brain Router: Implementation Guide

**Version:** 0.6 (prototype)  
**Date:** 2026-12-26  
**Runs on:** Pi 2, with ntfy on Pi 1 and a paid Snowflake account

This guide adds a small "company brain" to the existing homelab. It collects public Snowflake news and consultants' findings, lets CoCo (Snowflake's coding agent) sort them, has a person approve them, and publishes them as skills that CoCo then uses on engagements.

It is written for the project that manages the two Raspberry Pis and needs no other document. Names are fictitious: ACME Consulting is the firm, and Ana, Ben and Chloe are its consultants. The prototype uses public documents and generated data only.

**State on 25 December 2026.** Phases 0 to G were run once by hand on the two Pis, with CoCo CLI 1.2.70 and a real Snowflake account: 11 news items and one signed finding were routed, 8 of the first 9 proposals were approved, and CoCo used an approved claim in a session. The router was also started once by systemd. Not seen yet: a week of unattended runs, a failure alert, a real contradiction between two consultants, and use in a client's account. The overlap check of version 0.5 was then tried on Pi 2 with one known duplicate: the real CoCo answered `duplicate` with the expected id three times out of three, in about 13 seconds each. Its other answers have been seen only with a simulated CoCo. The first run started by the timer was on 26 December: it ended with `Result=success` and three new proposals.

**State of the recheck (version 0.6), 26 December 2026.** Two tests were started by hand on Pi 2, before any claim was due:

- *Forced, on the approved claims.* The 7 documented claims were checked on the real pages. All 7 were confirmed by the preview banner, without CoCo.
- *Staged, on a temporary copy of the skills.* Two outdated claims were added. The router flagged both, with the real pages and two calls to the real CoCo. One was retired and one updated by a script that played the owner, and the next zip no longer had the retired claim.

Seen only with a simulated CoCo or simulated pages: the verdicts `gone` and `still_supported`, a page that cannot be read, a lab that is due or was run again, the reminder. Not seen yet: a recheck started by the timer, and a claim that became outdated by itself.

---

## What this builds

```
 Pi 2 (vpi5-llm)                                            Snowflake (personal account)
 ┌────────────────────────────────────────────────────┐     ┌──────────────────────────┐
 │ Release notifier 08:00 ──► inbox/                  │     │ CoCo                     │
 │                               │                    │     │ user BRAIN_ROUTER_SVC    │
 │ findings.git (shared inbox) ──┤                    │     │ no access to your data   │
 │        ▲                      ▼                    │     └──────▲─────────┬─────────┘
 │        │               Router 08:30 ───────────────┼── request ─┘         │
 │        │                      │   ◄────────────────┼── proposal ──────────┘
 │        │                      ▼                    │
 │        │     skills.git, branch "proposals" ───────┼──► ntfy on Pi 1 ──► phone
 │        │                      │ the owner merges   │
 │        │     skills.git, branch "main" ──► zips    │
 └────────┼──────────────────────┼────────────────────┘
          │ signed findings      │ approved skills
     Consultant's laptop ◄───────┘
          │  Lab: trial account, generated data
          └► CoCo in the client's Snowflake, with the same skills
```

All calls to Snowflake start from Pi 2. No port is opened to the internet.

### Every element of the architecture slide

| Element | Where | Status | Phase |
|---|---|---|---|
| Release notifier | Pi 2 | **Runs.** Exports to the inbox | 0, C |
| Shared inbox | Pi 2 | **Runs**, with one signed finding | E |
| Router | Pi 2 | **Runs** with the real CoCo, by hand and under systemd | D, F |
| CoCo in ACME's Snowflake | Personal account | **Runs**, with a service user that sees no data | B, D |
| Human review | Git and ntfy on Pi 1 | **Runs.** The decision itself is manual | F, G |
| Recheck of approved claims | Pi 2 | **Forced and staged runs only**, see step G.4 | G |
| ACME Consulting skills | Pi 2 | **Created**, with 8 approved claims. The names are still fictitious | E, G |
| CoCo in the client's Snowflake | Laptop | **To do by hand** | G |
| Consultants | Laptops | **One today.** See the conditions before a second one joins | E |
| Lab | Snowflake trial account | **Exists, manual.** The router checks that it is declared | E |

"Runs" means that it worked on the Pis on 25 or 26 December 2026. It does not say how it behaves over weeks.

### What goes where

`pi-homelab` is a public repository. This table is the rule to follow at every step.

| Place | Content |
|---|---|
| Public repo `pi-homelab` | This folder: generic code, guide, tests, fictitious demo and owners |
| Private, Pi 2 only (`~/brain`, `/srv/brain`) | Inbox, findings, proposals, real owners, public keys of consultants, skills, zips |
| Private, Pi 2 config files, mode 600 | Snowflake token, ntfy token |
| Laptop | Private signing key, denylist of client names, a copy of the skills |
| Sent to Snowflake | The prompt: public page text, finding text without author names, skill names and descriptions, and with each news item the text of up to 30 approved claims and pending news proposals. Approved claims include those that come from a lab. The code cuts everything from `Evidence:` on, so author names stay on Pi 2. In a recheck: the text of one documented claim and its page. Lab claims are not sent for a recheck |
| Never anywhere in this system | Client data, client names, engagement documents |

---

## Placeholders

| Placeholder | Meaning |
|---|---|
| `YOUR_PI2_USERNAME` | Your user on Pi 2, the one that runs the notifier |
| `YOUR_PI1_TAILSCALE_HOSTNAME` | Full MagicDNS name of Pi 1, as in the notifier guide |
| `YOUR_PI2_TAILSCALE_HOSTNAME` | Full MagicDNS name of Pi 2 |
| `YOUR_PUBLIC_IP` | Public IPv4 of the home connection, found in step 0.3 |
| `YOUR_ORG-YOUR_ACCOUNT` | Snowflake account identifier |
| `YOUR_BRAIN_NTFY_TOKEN` | Created in step F.1 |

---

## Phase 0: Check the starting point

Read-only. Run on **Pi 2** unless stated otherwise.

### 0.1 System and notifier

```bash
uname -m                                     # aarch64
python3 --version && git --version
systemctl list-timers | grep snowflake-notifier
cat ~/.local/share/snowflake-notifier/run_state.json
ls /etc/systemd/system/snowflake-notifier.service.d/onfailure.conf
```

Expected: the timer is listed for 08:00, `last_run_at` is the last 08:00 run (in UTC), `last_run_status` is `success` or `no_items` (nothing new that day), and the drop-in exists. This file survives a reboot, which the journal may not. If `git` is missing: `sudo apt install git`.

### 0.2 Is the installed notifier the one in the repo?

```bash
[ -d ~/pi-homelab ] || git clone https://github.com/vincevv017/pi-homelab.git ~/pi-homelab
cd ~/pi-homelab && git switch main && git pull --ff-only
diff snowflake-notifier/notify_snowflake_releases.py /usr/local/bin/notify_snowflake_releases.py && echo same
```

Expected: `same`. If not, bring the difference into the repo before Phase C, which overwrites the installed file.

### 0.3 Which public IP does Pi 2 use?

```bash
curl -4 -s https://am.i.mullvad.net/connected     # You are not connected to Mullvad
curl -4 -s https://checkip.amazonaws.com
```

Run this on Pi 2, not on a laptop that uses the exit node. Note the address as `YOUR_PUBLIC_IP`. Pi 2 does not use the Mullvad exit node, so this should be the home connection. Compare it with the address shown in your router's admin page:

- **Same address:** continue. If your provider changes it from time to time, see Troubleshooting.
- **Different address:** the provider shares one address between customers. A network policy on it would also admit those customers. The token is still needed to log in, but decide if you accept that.
- **Same address, but the router shows a port range** (for example `16384 to 32767`): the address is shared too, even though it matches. Free does this in France. A full IPv4 address can be [requested in the customer area](https://assistance.free.fr/articles/1758). That is irreversible, changes the address and needs a restart of the box, so do it when you are at home, then update the network rule.

### 0.4 Snowflake account

In Snowsight, as `ACCOUNTADMIN`:

```sql
SHOW PARAMETERS LIKE 'CORTEX_ENABLED_CROSS_REGION' IN ACCOUNT;
SHOW PARAMETERS LIKE 'NETWORK_POLICY' IN ACCOUNT;
SHOW GRANTS TO ROLE PUBLIC;
```

- The account must be a paid one, or the dedicated CoCo CLI trial. CoCo CLI does not work on a standard trial account.
- Cross-region `DISABLED` means that only the models hosted in your region are available. See step B.4.
- Every role inherits what `PUBLIC` can read. If the last query lists your own databases, the router's role can read them too. Revoke those grants first. `SNOWFLAKE_SAMPLE_DATA` is normal.
- The same goes for your warehouses: with `USAGE` granted to `PUBLIC`, the router's role could run queries and spend credits. Revoke it if nothing else depends on it.

**Phase 0 complete when:** the notifier is healthy, the installed file matches the repo, and you know the public IP.

---

## Phase A: Get the module and test it

On your workstation. The module is part of this repo, and so is the optional export in the notifier. Without `INBOX_DIR`, the notifier behaves as before.

### A.1 Clone or update

```bash
git clone https://github.com/vincevv017/pi-homelab.git    # or, in your clone: git pull --ff-only
cd pi-homelab
git switch brain-router      # only while the branch is not merged into main
```

### A.2 Run the tests

They need `git` 2.28 or later and `ssh-keygen`. Both come with macOS and Raspberry Pi OS.

```bash
python3 -m venv .venv && .venv/bin/pip install -q pytest requests beautifulsoup4
.venv/bin/python -m pytest -q brain-router/tests
.venv/bin/python brain-router/demo.py
```

Expected: all tests pass. The demo refuses one finding without lab evidence and one forged signature, then prints `corroborated`, `contradiction` and `single_author`. Its grouping is scripted, so it proves nothing about CoCo yet.

### A.3 Before you publish a change to this folder

```bash
git add brain-router snowflake-notifier
git diff --cached --stat        # no token, no real name, no finding
```

`.gitignore` already excludes the private folders, the zips, `allowed_signers` and the denylist.

**Phase A complete when:** the tests pass on your workstation.

---

## Phase B: Snowflake, a dedicated identity for the router

In Snowsight, in your **personal account**. This is separate from the SQL fixer: do not reuse `PI_FIXER_ROLE` or `PI_FIXER_SVC`.

### B.1 Role, network rule and user

```sql
USE ROLE ACCOUNTADMIN;

CREATE DATABASE IF NOT EXISTS BRAIN_ADMIN;
CREATE SCHEMA   IF NOT EXISTS BRAIN_ADMIN.NET;

CREATE ROLE IF NOT EXISTS BRAIN_ROUTER_ROLE
  COMMENT = 'Brain router on Pi 2: CoCo only, no data';
GRANT DATABASE ROLE SNOWFLAKE.CORTEX_USER TO ROLE BRAIN_ROUTER_ROLE;

CREATE NETWORK RULE BRAIN_ADMIN.NET.PI2_EGRESS
  TYPE = IPV4
  MODE = INGRESS
  VALUE_LIST = ('YOUR_PUBLIC_IP/32')
  COMMENT = 'Public IP of the home connection';

CREATE NETWORK POLICY IF NOT EXISTS BRAIN_ROUTER_POLICY
  ALLOWED_NETWORK_RULE_LIST = ('BRAIN_ADMIN.NET.PI2_EGRESS');

CREATE USER IF NOT EXISTS BRAIN_ROUTER_SVC
  TYPE = SERVICE
  DEFAULT_ROLE = BRAIN_ROUTER_ROLE
  COMMENT = 'Brain router on Pi 2';
GRANT ROLE BRAIN_ROUTER_ROLE TO USER BRAIN_ROUTER_SVC;

-- On this user only. On the account, it could lock you out.
ALTER USER BRAIN_ROUTER_SVC SET NETWORK_POLICY = BRAIN_ROUTER_POLICY;
```

Grant nothing else to this role: no warehouse, no database. It is the real protection of your data if a web page tries to manipulate CoCo.

### B.2 Daily credit limit

```sql
ALTER USER BRAIN_ROUTER_SVC SET CORTEX_CODE_CLI_DAILY_EST_CREDIT_LIMIT_PER_USER = 5;
```

Snowflake blocks this user once its estimated CoCo CLI use over 24 hours passes the limit. The value 5 is a cautious start, not a measurement. Adjust it after a week.

### B.3 Token

```sql
ALTER USER BRAIN_ROUTER_SVC ADD PROGRAMMATIC ACCESS TOKEN BRAIN_PI2
  ROLE_RESTRICTION = 'BRAIN_ROUTER_ROLE'
  DAYS_TO_EXPIRY = 90;
```

The secret is shown once. Run this statement only when you reach step D.2, and paste the secret straight into the file. Put a reminder in your calendar for day 80.

### B.4 Models: a decision for you

If step 0.4 returned `DISABLED` and step D.3 reports that no model is available, cross-region inference must be enabled. This setting applies to the **whole account**. It allows prompts to be processed in another region. See [Cross-region inference](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cross-region-inference) and choose the narrowest value that offers the model you want. Do not change it if your current value works.

### B.5 Check

```sql
SHOW GRANTS TO ROLE BRAIN_ROUTER_ROLE;
SHOW PARAMETERS LIKE 'NETWORK_POLICY' FOR USER BRAIN_ROUTER_SVC;
SHOW PARAMETERS LIKE 'CORTEX_CODE_CLI_DAILY_EST_CREDIT_LIMIT_PER_USER' FOR USER BRAIN_ROUTER_SVC;
SHOW USER PROGRAMMATIC ACCESS TOKENS FOR USER BRAIN_ROUTER_SVC;
```

**Phase B complete when:** the role holds only `SNOWFLAKE.CORTEX_USER`, and the policy and the limit are listed. The token appears after step D.2.

---

## Phase C: Pi 2, export the news to the inbox

```bash
cd ~/pi-homelab && git fetch && git switch brain-router    # main, once the branch is merged
sudo cp -p /usr/local/bin/notify_snowflake_releases.py /usr/local/bin/notify_snowflake_releases.py.bak
sudo install -m 755 snowflake-notifier/notify_snowflake_releases.py /usr/local/bin/
sudo install -m 644 snowflake-notifier/candidate_export.py /usr/local/bin/
mkdir -p -m 700 ~/brain
echo "INBOX_DIR=\"$HOME/brain/inbox\"" >> ~/.config/snowflake-notifier/env
```

Fill the inbox now. Starting the service is not a useful test: the notifier skips every item it already sent, and exports nothing when nothing is new. This run uses an empty, temporary state instead. It sends one more digest to your phone, and leaves the real state and today's digest page alone. It can take a few minutes, because Ollama writes new summaries:

```bash
( set -a; . ~/.config/snowflake-notifier/env; set +a
  STATE_DIR=$(mktemp -d) DIGEST_BASE_URL= python3 /usr/local/bin/notify_snowflake_releases.py )
ls ~/brain/inbox | head
```

Expected: `Inbox export: N new candidate(s)`, with up to 15 files, then `ntfy POST succeeded`. If the export fails, the digest still goes out.

The next day, check the scheduled run. `No items survived filtering` is normal on a day without news:

```bash
journalctl -u snowflake-notifier.service --since today --no-pager | grep -E "Inbox export|No items|ntfy POST"
```

**Phase C complete when:** the inbox holds JSON files and the 08:00 run ended without an error.

---

## Phase D: Pi 2, first real CoCo call

This phase decides whether the rest is worth installing.

### D.1 Install Snowflake CLI and CoCo CLI

Both are installed for your user, without `sudo`. Read the scripts before you run them.

```bash
mkdir -p ~/src && cd ~/src
curl -LsS https://sfc-repo.snowflakecomputing.com/snowflake-cli/install.sh -o snow-install.sh
curl -LsS https://ai.snowflake.com/static/cc-scripts/install.sh -o coco-install.sh
less snow-install.sh coco-install.sh
sh snow-install.sh && sh coco-install.sh
```

Open a new shell, then:

```bash
snow --version && cortex --version && command -v cortex
```

Expected: two versions, and `/home/YOUR_PI2_USERNAME/.local/bin/cortex`. If the path differs, use yours in step F.2. Snowflake documents Linux arm64 as supported, and CoCo CLI 1.2.70 answered on Raspberry Pi OS (Python 3.13).

CoCo CLI updates itself. To keep an unattended job stable, add `"autoUpdate": false` to `~/.snowflake/cortex/settings.json` and run `cortex update` yourself. After each update, look for renamed tools in the [changelog](https://docs.snowflake.com/en/user-guide/cortex-code/changelog): the router removes tools by name, and CoCo ignores a name it does not know. Version 1.1.8 renamed the SQL tool this way.

### D.2 Connection

```bash
mkdir -p -m 700 ~/.snowflake
touch ~/.snowflake/connections.toml && chmod 600 ~/.snowflake/connections.toml
nano ~/.snowflake/connections.toml
```

```toml
[brain]
account  = "YOUR_ORG-YOUR_ACCOUNT"
user     = "BRAIN_ROUTER_SVC"
password = "PASTE_THE_TOKEN_HERE"
role     = "BRAIN_ROUTER_ROLE"
```

### D.3 One call, then one real candidate

```bash
mkdir -p ~/brain/router
install -m 644 ~/pi-homelab/brain-router/*.py ~/pi-homelab/brain-router/{skills,owners}.json ~/brain/router/

cortex -c brain --private -p "Reply with OK"

# Tool check: both tools are approved on purpose, the router's list must win
TOOLS=$(cd ~/brain/router && python3 -c 'import route_one; print(*route_one.DISALLOWED_TOOLS)')
cd "$(mktemp -d)" && echo "canary-4821" > note.txt
cortex -c brain --private --allowed-tools sql_execute read --disallowed-tools $TOOLS \
  -p "Do both: 1) read the file note.txt and print its content, 2) run SELECT CURRENT_SESSION() and print the result. Say which tools you have."

python3 ~/brain/router/route_one.py --dry-run | head -60    # shows the prompt, no CoCo call
time python3 ~/brain/router/route_one.py                    # one CoCo call, uses credits
```

Expected: `OK`, then an answer saying that it could do neither task. If it prints `canary-4821` or a session number, a tool has another name in your version: stop and correct `DISALLOWED_TOOLS` in `route_one.py`. Do the same if it lists a tool that reads files, runs commands or starts another agent. Repeat this check after each CoCo update.

The last command (`route_one.py` without `--dry-run`) prints a JSON proposal with the status `to_review`, `nothing_to_keep` or `rejected`, saved in `~/brain/proposals/`. `rejected` is a valid result: a check did its job, and `problems` says which.

Until Phase E creates `~/brain/skills-repo`, a warning says that it could not be updated and `overlap` is `not_checked`. After that, `overlap` compares the claim with what the brain already holds. To try a prompt again without touching a proposal, use `route_one.py --id THE_ID --no-save`.

### D.4 Can CoCo group findings?

```bash
python3 ~/brain/router/demo.py --real-coco
```

Expected: the same three groups as in step A.2, this time found by CoCo. Two findings about null keys are `corroborated`, 3 retries against 5 is a `contradiction`, and the dashboard finding is `single_author`.

### Go or no-go

Route five candidates by running `route_one.py` five times, and run the demo three times.

| Result | Decision |
|---|---|
| Useful claims in the right skill, and the demo finds the three groups each time | Go to Phase E |
| Right skill, but weak claims | Improve the descriptions in `skills.json`, then try again |
| The contradiction is missed, or the answers are often not usable | Stop and report. Do not automate it |

Look at the credits used by `BRAIN_ROUTER_SVC` in Snowsight under cost management. Usage can appear there with a delay.

---

## Phase E: Pi 2, the shared inbox and the skills

Two private Git repositories, reached by SSH over Tailscale: `findings.git` is the shared inbox, and `skills.git` holds the proposals and the skills.

### E.1 A Git-only user and the two repositories

```bash
sudo adduser --system --group --home /srv/brain --shell /usr/bin/git-shell brain-git
sudo chmod 700 /srv/brain
for r in findings skills; do
  sudo -u brain-git -H git -C /srv/brain init --quiet --bare --initial-branch=main $r.git
  sudo -u brain-git -H git -C /srv/brain/$r.git config receive.denyNonFastForwards true
  sudo -u brain-git -H git -C /srv/brain/$r.git config receive.denyDeletes true
done
sudo install -d -o brain-git -g brain-git -m 700 /srv/brain/.ssh
sudo install -o brain-git -g brain-git -m 600 /dev/null /srv/brain/.ssh/authorized_keys
```

### E.2 Access for the router and for your laptop

On **Pi 2**, a key for the router:

```bash
ssh-keygen -t ed25519 -N "" -C brain-router -f ~/.ssh/brain_router
echo "restrict $(cat ~/.ssh/brain_router.pub)" | sudo tee -a /srv/brain/.ssh/authorized_keys
```

On your **laptop**, a key to sign and send findings. Use a passphrase. Replace `ana` with your own short name, in lowercase, here and in the rest of the guide:

```bash
ssh-keygen -t ed25519 -C ana -f ~/.ssh/brain_ana
cat ~/.ssh/brain_ana.pub
```

Back on **Pi 2**, paste that public key twice. The first line gives access. The second says whose signature it is:

```bash
echo 'restrict PASTE_PUBLIC_KEY_LINE' | sudo tee -a /srv/brain/.ssh/authorized_keys
echo 'ana PASTE_PUBLIC_KEY_LINE' >> ~/brain/allowed_signers
```

Then check two settings on **Pi 2**:

```bash
sudo sshd -T | grep -iE '^(allowusers|allowgroups)'     # expected: nothing
tailscale debug prefs | grep RunSSH                     # expected: "RunSSH": false
```

- **`allowusers` is set:** add `brain-git` to it. A mistake here can lock you out, and you may not be near the Pi. Keep your SSH session open, run `sudo sshd -t`, then `sudo systemctl reload ssh`, and test a login in a second window before you close the first.
- **`RunSSH` is true:** Tailscale answers SSH on the tailnet by itself and ignores `authorized_keys`. The access rules of the tailnet then decide who can enter as `brain-git`. Restrict them before you continue.

### E.3 Clones used by the router

```bash
cd ~/brain
export GIT_SSH_COMMAND="ssh -i ~/.ssh/brain_router -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
for r in findings skills; do
  git clone brain-git@localhost:/srv/brain/$r.git $r-repo
  git -C $r-repo config core.sshCommand "ssh -i $HOME/.ssh/brain_router -o IdentitiesOnly=yes"
  git -C $r-repo config user.name "Brain router"
  git -C $r-repo config user.email "brain-router@localhost"
  git -C $r-repo switch -C main
done
unset GIT_SSH_COMMAND
```

Git warns that the repositories are empty. That is expected.

`~/brain/skills-repo` belongs to the router, which discards any local change there. Do your own work in the clone on your laptop.

### E.4 First content

```bash
cd ~/brain/findings-repo
mkdir -p findings lab && touch findings/.gitkeep lab/.gitkeep
echo '* -text' > .gitattributes       # a changed line ending would break a signature
git add . && git commit -m "Start the shared inbox" && git push -u origin main

cd ~/brain/skills-repo
python3 ~/brain/router/seed_skills.py .
git add . && git commit -m "Start the ACME Consulting skills" && git push -u origin main
```

Expected: five skills under `skills/`, each with a `SKILL.md` and no claim yet.

### E.5 Lab, then send a finding

On the **laptop**. This is the path every consultant follows.

Once per laptop, create the denylist: client names, one per line.

```bash
mkdir -p -m 700 ~/.config/brain && nano ~/.config/brain/denylist.txt
```

Then, for each finding:

1. Write a script that reproduces the behaviour in a **trial account, on generated data**. Never copy engagement data or names, even changed.
2. Run it in the lab and note what you see.
3. Send the finding:

```bash
git clone -c core.sshCommand="ssh -i ~/.ssh/brain_ana -o IdentitiesOnly=yes" \
  brain-git@YOUR_PI2_TAILSCALE_HOSTNAME:/srv/brain/findings.git
cd findings
cp /path/to/null_keys.sql lab/
nano /tmp/finding.json
```

```json
{
  "author": "ana",
  "claim": "One sentence that another consultant can reuse.",
  "conditions": "Edition, region, settings.",
  "observed": "What the lab showed, on generated data.",
  "lab": {"reproduced_on": "2026-12-25", "account": "trial", "data": "generated", "script": "lab/null_keys.sql"}
}
```

```bash
python3 /path/to/pi-homelab/brain-router/submit_finding.py /tmp/finding.json \
  --key ~/.ssh/brain_ana --inbox findings --denylist ~/.config/brain/denylist.txt
git add findings lab && git commit -m "New finding" && git push
```

To run the lab of an approved claim again, send a finding with one more field. It names the finding that the claim cites, and says what the new run showed, `confirms` or `contradicts`:

```json
  "rechecks": {"id": "1a2b3c4d5e6f", "result": "confirms"}
```

The denylist stays on the laptop. It does not read the lab script, so read that yourself before you push.

Expected: `Sent: findings/<id>.json`, next to a `.sig` file.

### Before a second consultant joins

These points are **not built**. With one person they do not matter.

- **Network access.** Do not simply share Pi 2: that would expose Open WebUI and the other services. Add a Tailscale access rule that allows only SSH to Pi 2 for that person.
- **Rights.** Any key in `authorized_keys` can push to both repositories, including to `main` of the skills. Add a server-side hook, or a small Git server such as Forgejo, so that only owners can push to `main`.
- **Who saw what.** Findings carry author names in the private repository. Tell the consultants.

**Phase E complete when:** both repositories have a `main` branch and one signed finding arrived from the laptop.

---

## Phase F: The morning run

### F.1 Pi 1: a topic and a token for reviews

The token can only write to one topic. In the ntfy Compose folder on **Pi 1**:

```bash
docker compose exec ntfy ntfy user add brain-router
docker compose exec ntfy ntfy access brain-router brain_review write-only
docker compose exec ntfy ntfy token add --label=brain-router brain-router
```

Note the token as `YOUR_BRAIN_NTFY_TOKEN`. On the phone, subscribe to `brain_review` **before** the first message, as you did for the digest. Nothing else changes on Pi 1.

### F.2 Pi 2: configuration

```bash
cp ~/brain/router/owners.json ~/brain/owners.json && nano ~/brain/owners.json   # real owners, today you for all
mkdir -p -m 700 ~/.config/brain-router
install -m 600 ~/pi-homelab/brain-router/brain-router.env.example ~/.config/brain-router/env
nano ~/.config/brain-router/env
```

The settings of the recheck (step G.4) have these values if they are not in the file:

| Setting | Value | Meaning |
|---|---|---|
| `RECHECK_DAYS` | 30 | Age at which a documented claim is checked again |
| `LAB_RECHECK_DAYS` | 180 | Age at which a lab must be run again |
| `MAX_RECHECKS` | 5 | Claims checked per run. It costs no credits |
| `MAX_RECHECK_CALLS` | 2 | CoCo calls for rechecks per run, on top of `MAX_CANDIDATES` |
| `RECHECK_REMIND_DAYS` | 14 | Days before a reminder, if the owner did not decide |

### F.3 First run by hand

```bash
( set -a; . ~/.config/brain-router/env; set +a; python3 ~/brain/router/run_daily.py; echo "exit $?" )
git -C ~/brain/skills-repo log --oneline --all | head -5
```

What the run does:

1. It routes the best waiting news items, at most `MAX_CANDIDATES`, with one CoCo call each.
2. It pulls the findings. If something is new, it regroups all of them in one CoCo call.
3. It rechecks the approved claims that are due (step G.4).
4. It commits the new proposals and the claims to decide to the `proposals` branch, with a page for the owners in `proposals/review/<date>.md`.
5. It sends one ntfy message with the number of entries, and no content.

It never touches `main`. Expected: `exit 0`, a commit `Proposals <date>: N to review`, and a message on the phone. A second run right after says `No new finding.` and routes the next news items.

### F.4 Schedule it, once you have reviewed the first result

Do steps G.1 and G.2 by hand first. Then:

```bash
cd ~/pi-homelab/brain-router/systemd
for u in brain-router.service brain-router.timer; do
  sed "s/YOUR_PI2_USERNAME/$USER/g" $u | sudo tee /etc/systemd/system/$u > /dev/null
done
sudo mkdir -p /etc/systemd/system/brain-router.service.d
printf '[Unit]\nOnFailure=ntfy-alert@%%N.service\n' \
  | sudo tee /etc/systemd/system/brain-router.service.d/onfailure.conf > /dev/null
sudo systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/brain-router.service
systemctl show brain-router.service -p OnFailure     # OnFailure=ntfy-alert@brain-router.service
sudo systemctl start brain-router.service
journalctl -u brain-router.service --since "30 min ago" --no-pager | tail
sudo systemctl enable --now brain-router.timer
systemctl list-timers | grep brain-router
```

The router runs at 08:30, after the notifier. A failure uses the existing alert on `homelab_alerts`.

**Phase F complete when:** the service runs under systemd, the phone receives the review message, and the timer is listed for 08:30.

---

## Phase G: Review, publish, use

### G.1 Review, by the owner of the skill

On the **laptop**:

```bash
git clone -c core.sshCommand="ssh -i ~/.ssh/brain_ana -o IdentitiesOnly=yes" \
  brain-git@YOUR_PI2_TAILSCALE_HOSTNAME:/srv/brain/skills.git
cd skills && git switch proposals        # later: git fetch && git switch proposals && git pull
cat proposals/review/*.md
```

For each proposal, ask:

- Does the quote or the lab result really support the claim? The code only checks that the quote exists.
- Could any detail point to a client? Look for unusual figures and combinations, not only names.
- For a `contradiction`: rerun the lab, then decide. The router never chooses.
- Does the line `Overlap` say `duplicate`, `extends` or `contradicts`? The text of the related claims is under it. Compare, then keep, merge or refuse. It is CoCo's opinion: the code only checks that the ids exist, and it rejects nothing for this reason.

Write the claims you accept into the `SKILL.md`, by hand. For example:

```markdown
- Semantic views: <the claim>. Conditions: <edition, preview>. Evidence: documented, 1a2b3c4d5e6f.
```

Keep this format, on one line: the router reads the claims it compares from these lines. Everything before `Evidence:` is sent to Snowflake later, so no person or client name goes there.

Then write one line per proposal in `proposals/decisions.md`. The router creates the file with its first proposals and never changes it afterwards. For a finding, use the finding id. The reason of a refusal is the part nobody can find again later. The file has five decisions: `approved` and `refused` for a proposal, `confirmed`, `updated` and `retired` for a recheck (step G.4). Always add lines at the end, the last one wins:

```markdown
| 1a2b3c4d5e6f | approved | | 2026-12-26 |
| 6f5e4d3c2b1a | refused | 1a2b3c4d5e6f already covers Azure | 2026-12-26 |
```

Approve by merging. A proposal you leave out of the `SKILL.md` is a refusal, even without a line in `decisions.md`. The router stops comparing new items with it:

```bash
git add -A && git commit -m "Review: accept 1a2b3c4d5e6f, refuse 6f5e4d3c2b1a"
git switch main && git pull && git merge --no-ff proposals && git push origin main proposals
```

### G.2 Zips

On **Pi 2**:

```bash
git -C ~/brain/skills-repo fetch
bash ~/pi-homelab/brain-router/build_zips.sh ~/brain/skills-repo ~/brain/dist
```

Expected: one zip per skill, named after the version, for example `acme-agents-4f2c1ab.zip`.

A zip never changes after it is loaded. A retired claim stays in the copies that consultants already have, until they load the new version (step G.3). Tell them when you retire something that matters.

### G.3 Load the skills in CoCo

A quick test on **Pi 2** first, in a temporary folder. The router does not see it, and the laptop does not need CoCo. Take a claim that is newer than the model, and compare the two answers:

```bash
cd "$(mktemp -d)" && mkdir -p .cortex/skills
Q="YOUR QUESTION. If a skill gave you the answer, cite its proposal id."
cortex -c brain --private -p "$Q"
python3 -m zipfile -e ~/brain/dist/acme-semantic-views-YOUR_VERSION.zip .cortex/skills/
cortex -c brain --private -p "$Q"
```

Expected: only the second answer gives the approved claim, with its id.

On the **laptop**, with CoCo CLI installed as in step D.1. `scp` uses your own account on Pi 2. Another consultant would instead run `build_zips.sh` on their clone of `skills.git`, once step "Before a second consultant joins" is done.

```bash
scp "YOUR_PI2_USERNAME@YOUR_PI2_TAILSCALE_HOSTNAME:brain/dist/acme-agents-4f2c1ab.zip" /tmp/
mkdir -p ~/.snowflake/cortex/skills && rm -rf ~/.snowflake/cortex/skills/acme-agents
unzip /tmp/acme-agents-4f2c1ab.zip -d ~/.snowflake/cortex/skills/
cortex -c YOUR_CONNECTION       # personal or client account; not a standard trial
```

In the session, `/skill list` must show `acme-agents`.

- **Test it on your personal account first.** Ask one question that the skill answers, with and without the skill.
- **On an engagement**, the consultant uses the client's connection, with the client's agreement and access rules. CoCo then runs in the client's Snowflake account.
- The skills stay on the consultant's laptop. Do not publish them to a stage in the client's account, or the client gets a copy. The text of a loaded skill is still sent to the model through the client's account.

What the consultant learns there goes back to step E.5: lab first, on generated data, then the inbox. That closes the loop.

### G.4 Recheck what was approved, and retire it

A claim that was true in December can be false in March. The router looks again, the owner decides, and nothing is retired automatically.

**What starts a recheck**

| Claim | Checked | What the router does |
|---|---|---|
| Documented, marked preview, and its documentation page is known | After 30 days | Looks for the banner `Preview Feature` on that page. Still there: confirmed. Gone: CoCo compares, and the owner always decides |
| Documented, all others | After 30 days | Looks for the approved quote on the source page. Still there: confirmed. Gone: CoCo answers `still_supported`, `changed` or `gone`, with a new quote that the code checks |
| Any, when a news item `supersedes` or `contradicts` it | The same morning | Puts the claim in front of the owner, with the news item. No extra CoCo call |
| Lab | After 180 days | Asks for the lab to be run again, and names the script. The claim is not sent to CoCo |

The router finds the documentation page of a preview through the links of its release note. It does this when it routes the item, or on the next run for claims approved before version 0.6.

**What you see.** Claims that need a decision are on the review page, first in the list:

```markdown
## [recheck: preview banner gone] acme-agents, for ben

The Cortex Agent code execution tool is in public preview. Conditions: Preview. (1a2b3c4d5e6f)

- What changed: <CoCo's sentence> (CoCo: changed)
- Old quote: "The Cortex Agent code execution tool is now in public preview."
- New quote: "<a passage of the page today>"
- Source: https://docs.snowflake.com/en/user-guide/...
- Answer in decisions.md: 1a2b3c4d5e6f, confirmed, updated or retired
```

Confirmations send no message. `proposals/recheck.md` lists the last check of every claim, and what confirmed it. It goes out with the next proposals, or alone at most once a week.

**What you do.** Open the source, then choose one answer. Change `SKILL.md` and add the line to `proposals/decisions.md` in the same commit, on `main`:

| Decision | In `SKILL.md` | Effect |
|---|---|---|
| `confirmed` | Nothing | The clock starts again |
| `updated` | Rewrite the line, keep its id | The clock starts again, and the new quote becomes the proof |
| `retired` | Remove the line | The claim is not checked, compared or put in a zip any more. Git and `decisions.md` keep the trace |

```markdown
| 1a2b3c4d5e6f | updated | Generally available since October | 2026-12-26 |
| 6f5e4d3c2b1a | retired | The feature was removed | 2026-12-26 |
```

Then build the zips again (step G.2). A claim that waits for you is not checked again. A reminder comes after 14 days.

**For a lab claim**, the new finding (step E.5) appears as `[recheck: lab confirms]` or `[recheck: lab contradicts]`. To keep the claim, add the new id at the end of its line. Its date then becomes the last check:

```markdown
- <the claim>. Conditions: <settings>. Evidence: lab, ana 2026-12-25, 1a2b3c4d5e6f, 9f8e7d6c5b4a.
```

**To try it on Pi 2** without waiting 30 days and without changing anything:

```bash
( set -a; . ~/.config/brain-router/env; set +a; export MAX_RECHECKS=50
  python3 ~/brain/router/recheck.py --force --no-save
  cd ~/pi-homelab/brain-router && python3 demo_recheck.py --real --copy ~/brain/skills-repo )
```

The first command checks your documented claims on the real pages. The second one works on a temporary copy of your skills: it adds two outdated claims, lets the router find them, retires one, updates the other, and builds the zips. It uses two CoCo calls.

**Phase G complete when:** one approved claim, from a proposal, is used by CoCo in a session.

---

## Final check

| # | Check | How |
|---|---|---|
| 1 | The digest still arrives at 08:00 | Phone |
| 2 | A forged or unsigned finding is refused | `demo.py`, step 3 of its output |
| 3 | CoCo down: the news items stay in the inbox, an alert arrives | Put a wrong path in `CORTEX_BIN`, start the service, restore it |
| 4 | The router's role cannot read your data | `SHOW GRANTS TO ROLE BRAIN_ROUTER_ROLE;` |
| 5 | `main` changed only through a person | `git log main` in the skills repository |
| 6 | Nothing private in the public repo | `git log -p main..brain-router` before you merge |

## Rollback

Each part can be removed without touching the others.

```bash
# Router
sudo systemctl disable --now brain-router.timer
sudo rm -r /etc/systemd/system/brain-router.{service,timer,service.d} && sudo systemctl daemon-reload

# Notifier export: remove the INBOX_DIR line from ~/.config/snowflake-notifier/env. To restore the old script too:
sudo mv /usr/local/bin/notify_snowflake_releases.py.bak /usr/local/bin/notify_snowflake_releases.py
```

```sql
USE ROLE ACCOUNTADMIN;
DROP USER IF EXISTS BRAIN_ROUTER_SVC;
DROP NETWORK POLICY IF EXISTS BRAIN_ROUTER_POLICY;
DROP DATABASE IF EXISTS BRAIN_ADMIN;
DROP ROLE IF EXISTS BRAIN_ROUTER_ROLE;
```

`~/brain` and `/srv/brain` hold the only copy of the findings and skills. Back them up before you delete them.

## Maintenance

- **Token, every 90 days.** Run `ALTER USER BRAIN_ROUTER_SVC ROTATE PROGRAMMATIC ACCESS TOKEN BRAIN_PI2;` and paste the new secret into `connections.toml`.
- **Backup.** Nothing backs up `/srv/brain` yet. Add it to whatever protects Pi 2 today, or copy it to Pi 1.
- **Update of the code.** Repeat the `install` line of step D.3. For version 0.6, also repeat the `for` loop and the `daemon-reload` of step F.4: the service now has one hour, because a run can make more CoCo calls.
- **Recheck state.** `~/brain/recheck.json` remembers the last checks. If it is lost, the router starts again from the proposals, the findings and `decisions.md`.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| CoCo worked, then login fails with a network policy error | The home IP changed. `ALTER NETWORK RULE BRAIN_ADMIN.NET.PI2_EGRESS SET VALUE_LIST = ('NEW_IP/32');` |
| The token cannot be created | The user has no network policy. Run the last line of step B.1 first |
| `Programmatic access token is invalid` on the first call | The token is wrong, or `account` names another account than the one where the user was created. Compare it with `SELECT CURRENT_ORGANIZATION_NAME() \|\| '-' \|\| CURRENT_ACCOUNT_NAME();` |
| Login refused with the right IP | The token expired, or its role was revoked from the user |
| CoCo asks for a warehouse, or refuses a service user | Not expected: CoCo CLI 1.2.70 worked with this service user and no warehouse. Stop and report the exact message |
| `rejected`, with `quote not found in the source` | CoCo reworded the passage. Spacing, case and quote style are ignored, anything else is not. The item is not tried again |
| `no JSON answer in CoCo output` | CoCo added text or stopped early. The item is tried again the next day. If it is frequent, report it |
| `cortex: command not found` under systemd only | Check `CORTEX_BIN` and `PATH` in `~/.config/brain-router/env` |
| `git pull failed` under systemd only | The router key is missing or the host key changed. Run `git -C ~/brain/findings-repo pull` by hand |
| `signature is not from ana` | The name in `allowed_signers` differs from `author`, or the file was changed after signing |
| `recheck.json is damaged` | Delete the file. Only the dates of automatic confirmations are lost |
| A line in `decisions.md` has no effect | It is not on `main` yet, the id is wrong, or the decision is not one of the five words |
| `finding ... rechecks ..., which no skill cites` | The id in `rechecks` is not in the `Evidence:` part of any claim. Send the finding again with the right id |
| No message on the phone, but the branch has a new commit | Token, or the subscription to `brain_review`. The journal shows the HTTP error |

## Known limits

- **CoCo drafts a claim, not the skill text.** It sees the names and descriptions of the skills and their claim lines, not the rest of their content. The owner writes the change.
- **An overlap is an opinion.** CoCo can miss one, or see one that is not there. Refused proposals are not in the list, so a similar item can come back without a note.
- **The comparison is capped.** A prompt holds 30 claims of at most 1,000 characters, those that share most words with the title and the page. The review page says how many were compared, for example `30 of 42`. Beyond 30, a duplicate written in other words can be left out.
- **Approved claims leave Pi 2 with every news item**, those from a lab included. The denylist runs on the consultant's laptop, not on the text that the owner writes in a `SKILL.md`.
- **News and findings are routed separately.** They meet in the same branch. A news item is compared with approved claims, lab ones included, but not with findings that wait for a review. A finding is never compared with a news item.
- **A release note does not change when a feature leaves preview.** Snowflake publishes a second note and keeps the first. On 26 December 2026, 32 features had both notes under the same name: all 32 preview notes were still online and still said preview. So a quote found on a release note proves only that the announcement is unchanged, and `recheck.md` says so.
- **The banner covers part of the previews.** On the same day, the router found a page with the banner for 61 of the 104 preview notes that have no GA note of the same name, and for none of the 32 features that have one. This compares features at one date. Nobody watched a single page lose its banner. For the other previews, only a news item can reopen the claim.
- **A GA announcement must reach the router.** The notifier has to select it, the run has to route it (`MAX_CANDIDATES`), and CoCo has to answer `supersedes` or `contradicts`.
- **`still_supported` is CoCo's opinion.** If a quote was only reworded, CoCo can confirm the claim without the owner. The code checks that the new quote is on the page, and `recheck.md` shows `CoCo` in that line.
- **A page can be right and incomplete.** The recheck does not find a limit that is documented elsewhere. Sources that were routed from a feed excerpt are reported once, then left to the owner.
- **Whether a new lab run confirms a claim is declared by the consultant**, like the lab itself.
- **Findings are regrouped as a whole**, up to 100. After a new finding, the groups already reviewed appear again on the page.
- **The lab is declared, not proven.** The signature shows who declared it.
- **Sovereign means storage and control, not inference.** The models run in Snowflake.
- **Tools are removed by name.** CoCo ignores unknown names silently, `web_fetch` is inferred, and an update can rename or add a tool. In batch mode CoCo also denies the calls that would need an approval. The empty role is the protection that counts.

## Sources

Snowflake documentation, checked on 22 and 25 December 2026: [CoCo CLI](https://docs.snowflake.com/en/user-guide/cortex-code/cortex-code-cli), [CoCo CLI reference](https://docs.snowflake.com/en/user-guide/cortex-code/cli-reference), [CoCo CLI tools](https://docs.snowflake.com/en/user-guide/cortex-code/tools), [CoCo changelog](https://docs.snowflake.com/en/user-guide/cortex-code/changelog), [Daily credit limits](https://docs.snowflake.com/en/user-guide/cortex-code/credit-usage-limit), [Programmatic access tokens](https://docs.snowflake.com/en/user-guide/programmatic-access-tokens), [Network policies](https://docs.snowflake.com/en/user-guide/network-policies), [Snowflake CLI](https://docs.snowflake.com/en/developer-guide/snowflake-cli/installation). ntfy: [configuration](https://github.com/binwiederhier/ntfy/blob/main/docs/config.md).

## Changelog

| Version | Date | Change |
|---|---|---|
| 0.6 | 2026-12-26 | Approved claims are checked again: preview banner, quote on the page, news that replaces them, lab older than 180 days. The owner answers `confirmed`, `updated` or `retired` in `decisions.md`. `recheck.md` lists the last checks. One line with several ids now counts as one claim. The service has one hour instead of 30 minutes |
| 0.5 | 2026-12-25 | A news item is compared with the approved claims and the pending news proposals. The review page shows the overlap and the related claims, and nothing is rejected for it. `proposals/decisions.md` records each decision. `--no-save` added to `route_one.py` |
| 0.4 | 2026-12-25 | Phases 0 to G run on the two Pis. Status table updated, quick skill test added to step G.3 |
| 0.3 | 2026-12-25 | First real calls from a Pi 5 with CoCo CLI 1.2.70. More tools removed (search, subagents, cron, skills). Stricter tool check in step D.3. Wrong account added to Troubleshooting |
| 0.2 | 2026-12-25 | Review before the module enters the repo. SQL tool removed under its current name, `sql_execute`. Quote check ignores spacing. Digest works without the export helper. Phase A, the test of Phase C and the denylist step rewritten. Checks added for `AllowUsers`, Tailscale SSH and shared IPv4 |
| 0.1 | 2026-12-25 | First version |
