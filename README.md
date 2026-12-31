# CS340 Slack bot

TweeterBot manages online and in-person passoff queues for CS340. `index.php` forwards incoming requests to `slackbot.py`, a thin entry point that verifies they were signed by Slack; the bot logic lives in the `bot/` package (see [Code layout](#code-layout)). Queue data is stored in `db/queue.sqlite` (see [Private files](#private-files) for where `db/` and `secrets/` live).

## Student commands

| Command             | Action                                                                        |
| ------------------- | ----------------------------------------------------------------------------- |
| `/passoff-online`   | Join the online queue.                                                        |
| `/passoff-inperson` | Choose whether group passoff is OK in a popup, then join the in-person queue. |
| `/passoff`          | Show the two join commands.                                                   |
| `/wait`             | Show queue sizes and your position.                                           |
| `/queue`            | List both queues with join times.                                             |
| `/nevermind`        | Leave your queue.                                                             |

Students can join only one queue at a time. In-person queue order starts when the form is submitted; canceling does not join. The form requires an explicit Yes or No. Submitting it announces the join in the channel where the command was used; the student's answer is shown only to them. To switch queues or change your preference, leave and rejoin, which resets your place. Positions count people ahead, starting at zero.

## TA commands

| Command                | Action                                                              |
| ---------------------- | ------------------------------------------------------------------- |
| `/next`                | Call the longest-waiting student across both queues.                |
| `/next-online`         | Call the next online student and ask them to DM the TA a Zoom link. |
| `/next-inperson`       | Call the next in-person student individually.                       |
| `/next-group <number>` | Call up to that many consenting in-person students together.        |
| `/nevermind @student`  | Remove a student from either queue.                                 |
| `/clearqueue`          | Clear both queues and announce who was removed.                     |
| `/closequeue`          | Announce closing and clear both queues. New joins remain enabled.   |
| `/ta`                  | List TAs.                                                           |
| `/ta add @student`     | Grant TA access.                                                    |
| `/ta rmv @student`     | Remove TA access. The last TA can't be removed.                     |
| `/bottest`             | Check the server and Slack setup, and send you a test DM.           |
| `/errorlog`            | Get the bot's error log (`db/error.log`) as a direct message.       |
| `/errorlog clear`      | Empty the error log.                                                |

### Group consent and fairness

`/next-group 3` calls and removes up to three students who agreed to group passoff. The number must be a whole number from 1 to 5. Values outside that range and decimals are rejected without changing the queue. The online queue is unaffected.

Groups never skip someone who requested an individual passoff. Selection stops before that student, even if it makes a smaller group. When they reach the front, `/next-group` removes nobody and tells the TA to use `/next-inperson` before calling another group. This prevents later arrivals from repeatedly overtaking them; TAs must serve individual students to keep the queue moving.

### Notifications and join times

Every `/next*` command mentions the called students in the channel and also sends each of them a DM. If a DM fails or can't be confirmed, the channel announcement still goes out and asks the TA to make sure the student saw it. The reason is written to `/errorlog`. Called students leave the queue whether or not the DM arrives.

`/queue`, `/closequeue`, and `/clearqueue` show when each student joined, in the reader's own time zone. Students who joined before join times were recorded show "join time unknown".

## Slack configuration

Manage the app at [api.slack.com/apps](https://api.slack.com/apps) under **TWEETER BOT**. If it isn't visible, ask a professor for workspace admin on Slack or for Collaborator access on the app.

`<URL>` below is the public HTTPS address of `index.php`. It is the same everywhere.

| Settings page | What to set |
| --- | --- |
| **Basic Information** | Copy the **Signing Secret** from **App Credentials** into the [secrets file](#secrets-file). |
| **OAuth & Permissions** | Add the [bot token scopes](#bot-token-scopes) below. |
| **Interactivity & Shortcuts** | Turn on, with **Request URL** `<URL>`. Without it, the in-person form opens but can't be submitted. |
| **Slash Commands** | Register the [commands](#slash-commands) below. |
| **App Home** | Turn on the **Messages Tab** so users can open the bot's DMs. |
| **Install App** | Install the app, then copy the **Bot User OAuth Token** (`xoxb-...`) into the [secrets file](#secrets-file). Reinstall after changing scopes. |

Leave **Socket Mode** off; when it is on, Slack stops sending requests to `<URL>`. The bot doesn't use **Event Subscriptions** or **Incoming Webhooks**.

### Bot token scopes

| Scope | Used for |
| --- | --- |
| `commands` | Slash commands. Slack usually adds this when you create one. |
| `chat:write` | DMs to students called by the `/next*` commands, and the `/bottest` test DM. |
| `im:write` | Opening the DM for `/errorlog`. |
| `files:write` | Sending the log file for `/errorlog`. |

The in-person form and channel announcements need no extra scope.

### Slash commands

Register each command with **Request URL** `<URL>`. Turn on **Escape channels, users, and links** where shown; without it, the bot can't read @-mentions.

| Command | Usage hint | Escape |
| --- | --- | --- |
| `/passoff` | | |
| `/passoff-online` | | |
| `/passoff-inperson` | | |
| `/wait` | | |
| `/queue` | | |
| `/nevermind` | `[@student]` | On |
| `/next` | | |
| `/next-online` | | |
| `/next-inperson` | | |
| `/next-group` | `<number>` | |
| `/clearqueue` | | |
| `/closequeue` | | |
| `/ta` | `[add\|rmv @student]` | On |
| `/bottest` | | |
| `/errorlog` | `[clear]` | |

Remove any old `/next_group` registration.

### Check the setup

One TA can do this alone, in order, even while students are waiting. Use a private channel, because step 2 posts a message there.

| Step | Expect | What it confirms |
| --- | --- | --- |
| 1. `/bottest` | No `FAIL` lines, and a DM from the bot | URL, signing secret, TA list, server setup, bot token, scopes, and DMs |
| 2. `/passoff-inperson`, then submit the form | The popup says you joined, and the channel is told | Interactivity and channel announcements |
| 3. `/nevermind @yourself` | "Successfully removed" | Escaping for `/nevermind`; also takes you back out of the queue |
| 4. `/ta add @yourself` | "User is already a TA" | Escaping for `/ta`; changes nothing |

For most updates, step 1 is enough. Do all four after changing the Slack app's settings or the in-person form. If you registered a new command, run it once too.

There is no need to try the other commands by hand: the [automated tests](#development) cover queue order, group rules, and permissions. If something fails, see [Troubleshooting](#troubleshooting).

## Deployment and data

Production runs on the CS lab machines, which you can reach over SSH. Contact OIT on the first floor of the TMCB if you need filesystem permissions.

```
/users/groups/cs340ta/
├── public_html/
│   └── slack/                               This repo
└── slackbot-private/
    ├── db/
    │   ├── queue.sqlite                     Queues and TA access; created automatically
    │   ├── error.log                        Error log; created automatically
    │   └── error.log.1                      Older entries, once error.log reaches 256 KB
    └── secrets/
        ├── slackbot_authkeys.json           Bot token and signing secret
        ├── ta_slack_member_ids.json         TA list, imported into the database once
        └── backup_slack_member_ids.json     Backup TA list for recovery
```

Never commit anything in `db/` or `secrets/`.

### Server requirements

- PHP 7 or newer with `proc_open` enabled
- Python 3.10 or newer with SQLite support, available as `python3`; no third-party packages
- Web server access to read `secrets/` and write to `db/` and the files in it

### Private files

`public_html` is served to the internet, so the bot **refuses to run** if `secrets/` and `db/` would be inside it. Slack then shows an error for every command, and the web server's error log says `Refusing to run`.

The bot looks for both folders in `slackbot-private/`, beside `public_html`. Set the `SLACKBOT_PRIVATE_DIR` environment variable to use another location. In a checkout outside `public_html`, such as on your own computer, it falls back to the repo folder.

#### Secrets file

`secrets/slackbot_authkeys.json` needs both values. **If the signing secret is missing or wrong, the bot rejects every request.**

```json
{
  "SLACK_BOT_TOKEN": "xoxb-...",
  "SLACK_SIGNING_SECRET": "..."
}
```

### Preflight check

`preflight.py` checks Python, SQLite, the private folder, secrets, permissions, and the database. It changes nothing.

```bash
python3 preflight.py           # local checks only
python3 preflight.py --slack   # also check the bot token and its scopes with Slack
```

`FAIL` must be fixed. `WARN` needs a look; for example, a pending database upgrade is a warning. The exit code is 1 if anything failed.

These results describe **your account on the command line**. The web server can use a different account, PHP, or Python, so run `/bottest` in Slack after deploying to repeat all of these checks there.

### Deploying an update

Commit and push from a local checkout. Avoid committing from the lab machines because of repository permissions. Then, on the server:

1. **Back up the database.** This is safe while the bot is running:

   ```bash
   cd /users/groups/cs340ta/slackbot-private
   python3 -c "import sqlite3, sys; sqlite3.connect('db/queue.sqlite').backup(sqlite3.connect(sys.argv[1]))" ~/queue-backup-$(date +%F-%H%M).sqlite
   ```

2. **Check the new version before it goes live.** Pulling takes effect immediately, so check a separate copy first. Replace `main` with the branch you are deploying:

   ```bash
   cd /users/groups/cs340ta/public_html/slack
   git rev-parse HEAD             # note this for rollback
   git fetch
   git worktree add --detach ~/slackbot-check origin/main
   SLACKBOT_PRIVATE_DIR=/users/groups/cs340ta/slackbot-private python3 ~/slackbot-check/preflight.py --slack
   (cd ~/slackbot-check && python3 -m unittest discover -s tests -t .)
   git worktree remove ~/slackbot-check
   ```

3. **Pull:** `git pull`
4. **Update the Slack app** if the update adds scopes or commands. Reinstall it after changing scopes, and copy the bot token again if it changed.
5. **Test** as described in [Check the setup](#check-the-setup), starting with `/bottest`.

### Rolling back

```bash
cd /users/groups/cs340ta/public_html/slack
git switch --detach <commit noted before the update>
```

Run `git switch <branch>` to return to the normal version. Database upgrades only add columns and tables or rename an old table, so a version that already used `slackbot-private/` can keep using the upgraded database. Restore a backup only if data was damaged, because it discards every queue and TA change made since. Versions from before `slackbot-private/` also need `secrets/` and `db/` inside the repo folder, which exposes them; avoid going back that far.

### Database upgrades

The first request after an update upgrades the database in one transaction. If that fails, the database is left as it was. Requests after that don't repeat it.

- **Queue:** order is kept. For students who joined under an older version, a missing queue type becomes in-person, missing group consent becomes individual-only, and a missing join time shows as "join time unknown".
- **Old `tas(user)` table:** kept as `tas_legacy`, but **it doesn't grant access**, because its entries may be former TAs. TAs are imported from `ta_slack_member_ids.json` instead. Anyone who was only in the old table is listed in `/errorlog`; use `/ta add` for those who should have access.
- **Databases already fixed by hand** by renaming `tas` to `tas_old` need no change. `tas_old` is never used.
- **Any other layout** is left untouched, and the bot reports an error.

Don't switch the database to SQLite's WAL mode. It is unsafe if the folder is on NFS.

### TA access

TA access is stored in the database and managed with `/ta`. The first command that needs it imports `secrets/ta_slack_member_ids.json`, a JSON object of `{"<member ID>": "<name>"}`. After that, editing the file has no effect. The bot refuses to remove the last TA.

If no current TA is available to grant access:

1. Back up the database as shown above.
2. Copy `backup_slack_member_ids.json` over `ta_slack_member_ids.json` in `secrets/`, and make sure it lists someone who is available.
3. Clear the stored list from the `slackbot-private` folder. The next TA command imports the file again.

   ```bash
   python3 -c "import sqlite3; c = sqlite3.connect('db/queue.sqlite'); c.execute('DELETE FROM tas'); c.commit()"
   ```

### Moving from the old layout

Earlier versions kept `secrets/` and `db/` inside the repo folder and didn't check the signing secret. The bot is unavailable between steps 2 and 3, so do them together.

1. Add `SLACK_SIGNING_SECRET` to the secrets file, and back up the database.
2. Pull the new code.
3. Move both folders:

   ```bash
   cd /users/groups/cs340ta/public_html/slack
   mkdir ../../slackbot-private && chmod 711 ../../slackbot-private && mv secrets db ../../slackbot-private/
   ```

4. Older databases are open to every user on the machine. Check with `ls -l` that the web server user owns `queue.sqlite` or is in its group, then run `chmod 660` on it. New databases already have these permissions.
5. If the secrets were ever reachable from a browser, rotate the bot token and signing secret in the Slack app settings.

## Troubleshooting

Start with `/errorlog`, then `/bottest`. Each log entry has a time, a category, and the command that was running:

```
[2026-12-29T15:58:18-07:00] [slack_api] [/next by U123] Could not DM U456: ...
```

| Category | Meaning |
| --- | --- |
| `configuration` | A file, secret, or permission on the server is wrong. |
| `database` | SQLite failed or was locked, or an upgrade needs your attention. |
| `slack_api` | Slack answered with an error. |
| `network` | Slack couldn't be reached or didn't answer in time. |
| `internal` | Probably a bug in the bot. |

| Problem | What to do |
| --- | --- |
| Every command fails with HTTP 401 | The signing secret is missing, wrong, or unreadable by the web server. A wrong value isn't logged. |
| Every command fails with HTTP 500 | See the web server's error log. Usually `Refusing to run` (see [Private files](#private-files)) or an unsupported `python3`. |
| `missing_scope` | The log lists the needed and granted scopes. Add the needed one under **OAuth & Permissions**, then **reinstall the app**. |
| `invalid_auth`, `token_revoked`, or `account_inactive` | Copy the current bot token from the Slack app into the secrets file. |
| `ratelimited` | Wait for the time shown, then try again. |
| "Could not announce in the channel" | The student is in the queue, but the channel wasn't told. Slack only accepts the message within 30 minutes of the command, so a form left open longer causes this. |
| "DM ... may not have been sent" | Slack was slow. The bot doesn't send it again, to avoid duplicates. The channel message asks the TA to check with the student. |
| `no such column: user_id` | An old `tas` table with a version that can't upgrade it. Deploy the current version. |
| "The queue is busy, so nothing was changed" | Another command held the database for over a second. Try again. If it continues, check for a stuck process or a problem with the file server. |

## Development

Run the tests with `python3 -m unittest discover -s tests -t .`. They use a temporary folder and never contact Slack or touch the real database or secrets.

| File | Covers |
| --- | --- |
| `test_commands.py` | What each command does. Start here when adding or changing one. |
| `test_requests.py` | Signature checks, rejected requests, and crashes |
| `test_slack_api.py` | Slack errors and retries |
| `test_storage.py` | Simultaneous requests, database upgrades, and the log file |
| `test_setup.py` | The private folder and `preflight.py` |
| `helpers.py` | Shared setup, signed requests, and fake Slack replies |

### Code layout

```
preflight.py           Command-line setup check
slackbot.py            Entry point: verifies the request; slash commands go to the router, modal submissions to handlers/consent.py
bot/
  config.py            File paths (secrets/ and db/ location) and secret loading
  checks.py            Setup checks for preflight.py and /bottest
  deadline.py          Time budget that keeps each request within Slack's 3-second limit
  errors.py            Sorts errors into log categories and explains them to users
  router.py            Maps each command to its handler; marks which are TA-only
  auth.py              TA permission checks
  formatting.py        Queue list and position text
  handlers/
    student.py         /wait /passoff* /nevermind /queue
    ta.py              /next* /next-group /clearqueue /closequeue /ta /bottest
    errorlog.py        /errorlog, /errorlog clear
    consent.py         In-person consent modal (open + submission)
  slack/
    signature.py       Checks Slack's request signature
    request.py         Request, parsing the incoming command and @-mentions
    responses.py       send_message / send_error (the JSON reply to Slack)
    api.py             Outgoing Slack Web API calls (views.open, file upload, channel messages)
    notify.py          DMs to users, and which of them failed
  storage/
    database.py        Opens and upgrades the SQLite database
    queue_db.py        PersistentQueue (SQLite)
    ta_db.py           TaList, who has TA access (SQLite)
    errorlog.py        Writes, rotates, and reads db/error.log
```

`run()` routes slash commands to `run_action()` and modal submissions to `handle_interaction()`. To add a command, write its handler in `bot/handlers/` and register its name without the leading slash in `STUDENT_HANDLERS` or `TA_ONLY_HANDLERS` in `bot/router.py`. Handlers accept a `Request` and return `None`.

The request exposes `action`, `args`, `requester_id`, `trigger_id`, and `response_url`. Use `PersistentQueue` for queue access, `TaList` for TA access, and `parse_arg_as_user()` for user mentions. Queue selection and removal happen in a single transaction to prevent concurrent TAs from calling the same student.

Use `send_message()` for a private command response or `send_message(..., private=False)` for a channel announcement. Mention users as `<@USER_ID>`. Emit only one JSON response per request; modal submissions use Slack's response-action format.

Waiting on the database or Slack must fit in the time budget in `bot/deadline.py`. To change the database layout, add the step to both `pending_migrations()` and `migrate()` in `bot/storage/database.py`.
