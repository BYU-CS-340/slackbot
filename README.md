# CS340 Slack bot

TweeterBot manages online and in-person passoff queues for CS340. `index.php` forwards incoming requests to `slackbot.py`, a thin entry point that verifies they were signed by Slack; the bot logic lives in the `bot/` package (see [Code layout](#code-layout)). Queue data is stored in `db/queue.sqlite`.

## Student commands

| Command             | Action                                                                        |
| ------------------- | ----------------------------------------------------------------------------- |
| `/passoff-online`   | Join the online queue.                                                        |
| `/passoff-inperson` | Choose whether group passoff is OK in a popup, then join the in-person queue. |
| `/passoff`          | Show the two join commands.                                                   |
| `/wait`             | Show queue sizes and your position.                                           |
| `/queue`            | List both queues.                                                             |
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

## Slack configuration

Configure these settings before deploying:

1. Set `SLACK_BOT_TOKEN` in `secrets/slackbot_authkeys.json`. It is used to open the consent form.
2. Set `SLACK_SIGNING_SECRET` in the same file. Copy it from **Basic Information > App Credentials** in the Slack app settings. **The endpoint rejects all requests with HTTP 401 if this is missing or wrong**, so set it before deploying. Keep both secrets out of the repository.
3. In the [Slack app settings](https://api.slack.com/apps), select TWEETER BOT and register the commands listed above under **Slash Commands**, using the same Request URL pointing to `index.php`. Register the group command as `/next-group` with usage hint `<number>`; remove any old `/next_group` registration. Enable **Escape channels, users, and links** for commands that accept user mentions.
4. Under **OAuth & Permissions**, add the bot scopes `files:write` and `im:write` (used by `/errorlog` to send the log as a DM), then reinstall the app.
5. Enable **Interactivity & Shortcuts** and set its Request URL to the same endpoint so the bot receives form submissions.

If the app is not visible, ask a professor for workspace admin on Slack or Dev Collaboration in the app page. The popup uses Slack's [`views.open`](https://docs.slack.dev/reference/methods/views.open/) API and [modal submission callbacks](https://docs.slack.dev/surfaces/modals/).

## Deployment and data

Production is hosted on the CS lab machines at `/users/groups/cs340ta/public_html/slack`. SSH into a lab machine to access it. Contact OIT on the first floor of the TMCB if you need filesystem permissions.

### Keep secrets and data out of the web root

`public_html` is served to the internet, so `secrets/` and `db/` must not stay inside it. On the server, create `/users/groups/cs340ta/slackbot-private` and move both folders there together. The bot uses that folder automatically once it exists; until then it falls back to the repo folder. The web server user needs to read `secrets/` and write to `db/`. Set `SLACKBOT_PRIVATE_DIR` to use a different location. Paths to `secrets/` and `db/` in this README are relative to whichever folder is in use.

New databases are readable and writable only by their owner and group. A database created by an older version is open to every user on the machine; fix it with `chmod 660 db/queue.sqlite`, making sure the web server user is its owner or in its group.

If the folders were ever reachable from a browser, rotate the bot token and signing secret in the Slack app settings.

### Deploying

Commit and push from a local checkout, then pull changes on the server. Avoid committing from the lab machines because of repository permissions.

The server needs PHP 7 or newer (with `proc_open` enabled), Python 3.10 or newer with SQLite support, and write access to both `db/` and its database file. No third-party Python packages are required. Back up the database before deployment. Schema updates run automatically, preserving queue order. Legacy rows without a queue type become in-person entries; existing students without recorded consent default to individual-only passoff.

TA access is stored in the `tas` table of `db/queue.sqlite`. The first command that needs it imports `secrets/ta_slack_member_ids.json` (a JSON object of `{"<member ID>": "<name>"}`); after that, the file is ignored and only `/ta` changes access. The bot refuses to remove the last TA.

If nobody with TA access is available, back up the database, restore the JSON file from `secrets/backup_slack_member_ids.json`, and run `DELETE FROM tas;` on the database. The next TA command imports the file again.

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
  storage/
    queue_db.py        PersistentQueue (SQLite)
    ta_db.py           TaList, who has TA access (SQLite)
    errorlog.py        Appends failures to db/error.log
```


`run()` routes slash commands to `run_action()` and modal submissions to `handle_interaction()`. To add a command, write its handler in `bot/handlers/` and register its name without the leading slash in `STUDENT_HANDLERS` or `TA_ONLY_HANDLERS` in `bot/router.py`. Handlers accept a `Request` and return `None`.

The request exposes `action`, `args`, `requester_id`, and `trigger_id`. Use `PersistentQueue` for queue access, `TaList` for TA access, and `parse_arg_as_user()` for user mentions. Queue selection and removal happen in a single transaction to prevent concurrent TAs from calling the same student.

Use `send_message()` for a private command response or `send_message(..., private=False)` for a channel announcement. Mention users as `<@USER_ID>`. Emit only one JSON response per request; modal submissions use Slack's response-action format.
