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

Students can join only one queue at a time. In-person queue order starts when the form is submitted; canceling does not join. The form requires an explicit Yes or No and confirms the join privately. To switch queues or change your preference, leave and rejoin, which resets your place. Positions count people ahead, starting at zero.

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
| `/bottest`             | Show the parsed command, arguments, and requester ID.               |
| `/errorlog`            | Get the bot's error log (`db/error.log`) as a direct message.       |
| `/errorlog clear`      | Empty the error log.                                                |

### Group consent and fairness

`/next-group 3` calls and removes up to three students who agreed to group passoff. The number must be a whole number from 1 to 5. Values outside that range and decimals are rejected without changing the queue. The online queue is unaffected.

Groups never skip someone who requested an individual passoff. Selection stops before that student, even if it makes a smaller group. When they reach the front, `/next-group` removes nobody and tells the TA to use `/next-inperson` before calling another group. This prevents later arrivals from repeatedly overtaking them; TAs must serve individual students to keep the queue moving.

### Notifications and join times

Every `/next*` command mentions the called students in the channel and also sends each of them a DM. If a DM fails, the channel announcement still goes out and the reason is written to `/errorlog`.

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
| `chat:write` | DMs to students called by the `/next*` commands. |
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

| Try | What it confirms |
| --- | --- |
| `/bottest` as a TA | The URL, signing secret, and TA list work. |
| `/passoff-inperson`, then submit the form | The bot token and interactivity work. |
| `/next-inperson` after that | The student gets a DM, so `chat:write` works. This calls the first in-person student, so test with an empty queue. |
| `/ta add @someone` with a real new TA | Escaping works. |
| `/errorlog` | The log arrives as a file, so the DM scopes work. This only tests them if something has been logged. |

If every command fails with HTTP 401, the signing secret is missing, wrong, or unreadable by the web server. For other failures, check `/errorlog`.

## Deployment and data

Production runs on the CS lab machines, which you can reach over SSH. Contact OIT on the first floor of the TMCB if you need filesystem permissions.

| Path | Contents |
| --- | --- |
| `/users/groups/cs340ta/public_html/slack` | This repo |
| `/users/groups/cs340ta/slackbot-private` | `secrets/` and `db/` |

### Server requirements

- PHP 7 or newer with `proc_open` enabled
- Python 3.10 or newer with SQLite support, available as `python3`; no third-party packages
- Web server access to read `secrets/` and write to `db/` and the files in it

### Private files

`public_html` is served to the internet, so `secrets/` and `db/` must stay out of it. The bot looks for them in `slackbot-private/`, beside `public_html`. If that folder doesn't exist, it uses the repo folder, which is convenient for development but unsafe in production. Set the `SLACKBOT_PRIVATE_DIR` environment variable to use another location.

| File | Contents |
| --- | --- |
| `secrets/slackbot_authkeys.json` | Bot token and signing secret |
| `secrets/ta_slack_member_ids.json` | TA list, imported into the database once |
| `secrets/backup_slack_member_ids.json` | Backup TA list for [recovery](#ta-access) |
| `db/queue.sqlite` | Queues and TA access; created automatically |
| `db/error.log` | Error log; created automatically |

Never commit these files.

#### Secrets file

`secrets/slackbot_authkeys.json` needs both values. **If the signing secret is missing or wrong, the bot rejects every request.**

```json
{
  "SLACK_BOT_TOKEN": "xoxb-...",
  "SLACK_SIGNING_SECRET": "..."
}
```

### Moving from the old layout

Earlier versions kept `secrets/` and `db/` inside the repo folder and didn't check the signing secret. To upgrade such a server:

1. Add `SLACK_SIGNING_SECRET` to the secrets file.
2. Back up the database, then pull the new code. Older code can't find the folders once they move, so pull first.
3. Move both folders together. An empty `slackbot-private/` also stops the bot, because it is used as soon as it exists.

   ```bash
   cd /users/groups/cs340ta/public_html/slack
   mkdir ../../slackbot-private && chmod 711 ../../slackbot-private && mv secrets db ../../slackbot-private/
   ```

4. Older databases are open to every user on the machine. Check with `ls -l` that the web server user owns `queue.sqlite` or is in its group, then run `chmod 660` on it. New databases already have these permissions.
5. If the secrets were ever reachable from a browser, rotate the bot token and signing secret in the Slack app settings.

### Deploying an update

1. Commit and push from a local checkout. Avoid committing from the lab machines because of repository permissions.
2. On the server, back up the database and pull:

   ```bash
   cd /users/groups/cs340ta/public_html/slack
   cp -p ../../slackbot-private/db/queue.sqlite ~/queue-backup.sqlite
   git pull
   ```

3. If the update adds scopes or commands, update the Slack app too.
4. Run `/bottest` as a TA.

The database upgrades itself and keeps the queue order. For students who joined under an older version, a missing queue type becomes in-person, missing group consent becomes individual-only, and a missing join time shows as "join time unknown".

### TA access

TA access is stored in the database and managed with `/ta`. The first command that needs it imports `secrets/ta_slack_member_ids.json`, a JSON object of `{"<member ID>": "<name>"}`. After that, editing the file has no effect. The bot refuses to remove the last TA.

If no current TA is available to grant access:

1. Back up the database.
2. Copy `backup_slack_member_ids.json` over `ta_slack_member_ids.json` in `secrets/`, and make sure it lists someone who is available.
3. Clear the stored list from the `slackbot-private` folder. The next TA command imports the file again.

   ```bash
   python3 -c "import sqlite3; c = sqlite3.connect('db/queue.sqlite'); c.execute('DELETE FROM tas'); c.commit()"
   ```

## Development

Run the tests with `python3 -m unittest discover -s tests -t .`. They use a temporary folder, never the real database or secrets.

### Code layout

```
slackbot.py            Entry point: verifies the request; slash commands go to the router, modal submissions to handlers/consent.py
bot/
  config.py            File paths (secrets/ and db/ location) and secret loading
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
    api.py             Outgoing Slack Web API calls (views.open, file upload)
    notify.py          DMs to students
  storage/
    queue_db.py        PersistentQueue (SQLite)
    ta_db.py           TaList, who has TA access (SQLite)
    errorlog.py        Appends failures to db/error.log
```

`run()` routes slash commands to `run_action()` and modal submissions to `handle_interaction()`. To add a command, write its handler in `bot/handlers/` and register its name without the leading slash in `STUDENT_HANDLERS` or `TA_ONLY_HANDLERS` in `bot/router.py`. Handlers accept a `Request` and return `None`.

The request exposes `action`, `args`, `requester_id`, and `trigger_id`. Use `PersistentQueue` for queue access, `TaList` for TA access, and `parse_arg_as_user()` for user mentions. Queue selection and removal happen in a single transaction to prevent concurrent TAs from calling the same student.

Use `send_message()` for a private command response or `send_message(..., private=False)` for a channel announcement. Mention users as `<@USER_ID>`. Emit only one JSON response per request; modal submissions use Slack's response-action format.
