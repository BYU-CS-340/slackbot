<?php
// Copyright 2025 Brigham Young University. All rights reserved.

header('Content-type: application/json');

// Must match EXIT_UNAUTHORIZED in slackbot.py.
const EXIT_UNAUTHORIZED = 77;


function run_python_slackbot() {
  // Slack signs the exact bytes of the body, so forward it raw instead of $_POST.
  $request = json_encode([
    'body' => file_get_contents('php://input'),
    'timestamp' => $_SERVER['HTTP_X_SLACK_REQUEST_TIMESTAMP'] ?? '',
    'signature' => $_SERVER['HTTP_X_SLACK_SIGNATURE'] ?? '',
    // Lets the bot count its own startup time toward Slack's 3-second limit.
    'received_at' => $_SERVER['REQUEST_TIME_FLOAT'] ?? null,
  ]);

  // Use stdin: command-line arguments are visible to every user on the machine.
  $pipes = [];
  $process = proc_open(
    'python3 slackbot.py',
    [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['pipe', 'w']],
    $pipes,
    __DIR__
  );
  if (!is_resource($process)) {
    error_log('slackbot: could not start python3');
    http_response_code(500);
    return;
  }
  fwrite($pipes[0], (string) $request);
  fclose($pipes[0]);
  $output = stream_get_contents($pipes[1]);
  fclose($pipes[1]);
  // Never send stderr to Slack; it isn't JSON and can expose internals.
  $errors = stream_get_contents($pipes[2]);
  fclose($pipes[2]);
  $exit_code = proc_close($process);

  if ($errors !== '') {
    error_log("slackbot: $errors");
  }
  if ($exit_code === EXIT_UNAUTHORIZED) {
    http_response_code(401);
  } elseif ($exit_code !== 0 && $output === '') {
    http_response_code(500);
  }
  echo $output;
}

run_python_slackbot();
