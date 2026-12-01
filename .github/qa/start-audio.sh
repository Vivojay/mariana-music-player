#!/usr/bin/env bash
set -euo pipefail

pulse_runtime="$(mktemp -d "$RUNNER_TEMP/mariana-pulse.XXXXXX")"
export PULSE_RUNTIME_PATH="$pulse_runtime"
pulseaudio --daemonize=yes --exit-idle-time=-1 -n \
  --load=module-native-protocol-unix \
  --load="module-null-sink sink_name=mariana_ci"
export PULSE_SERVER="unix:$pulse_runtime/native"
pactl info
pactl set-default-sink mariana_ci
python -c 'import sounddevice; print(sounddevice.query_hostapis())'
printf 'PULSE_SERVER=%s\n' "$PULSE_SERVER" >> "$GITHUB_ENV"
