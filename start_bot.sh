#!/bin/bash
# Launcher script for the Slack print bot inside a tmux session.
# Called by the LaunchAgent on login. Creates a detached tmux session
# named "pixcut" running the bot, so you can attach with:
#   tmux attach -t pixcut

TMUX="$HOME/.local/bin/tmux"
SESSION="pixcut"
BOT="/Users/openclaw/liene-pixcut-s1-api/slack_print_bot.py"

# Kill any existing session (stale from previous boot)
"$TMUX" kill-session -t "$SESSION" 2>/dev/null

# Start a new detached tmux session running the bot
"$TMUX" new-session -d -s "$SESSION" "/usr/bin/python3 $BOT"
