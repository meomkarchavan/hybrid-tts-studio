#!/usr/bin/env bash
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"
export PYTHONUNBUFFERED=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$SCRIPT_DIR/.env"

# Load .env safely (handles CRLF and Windows paths)
if [ -f "$ENV_FILE" ]; then
    while IFS='=' read -r key val || [ -n "$key" ]; do
        key="${key//$'\r'/}"
        val="${val//$'\r'/}"
        [[ -z "$key" || "$key" =~ ^[[:space:]]*# ]] && continue
        key="$(printf '%s' "$key" | xargs)"
        # Strip surrounding single or double quotes
        val="${val#\"}" ; val="${val%\"}"
        val="${val#\'}" ; val="${val%\'}"
        case "$key" in
            VOICE_SAMPLE_PATH|VOICE_REF_TEXT|COLAB_SESSION|COLAB_GPU)
                export "$key=$val"
                ;;
        esac
    done < "$ENV_FILE"
fi

SESSION="${COLAB_SESSION:-hybrid-tts}"
GPU="${1:-${COLAB_GPU:-T4}}"

if ! command -v colab >/dev/null 2>&1; then
    echo "Error: 'colab' CLI not found in WSL. Install with: uv tool install --with keyrings.alt google-colab-cli"
    exit 1
fi

to_wsl_path() {
    local p="$1"
    p="${p#\"}" ; p="${p%\"}"
    p="${p#\'}" ; p="${p%\'}"
    if [[ "$p" =~ ^[A-Za-z]:\\ ]] || [[ "$p" =~ ^[A-Za-z]:/ ]]; then
        wslpath -u "$p"
    else
        printf '%s' "$p"
    fi
}

# Resolve voice sample from .env, fallback locations, or interactive prompt
VOICE_SAMPLE=""
if [ -n "${VOICE_SAMPLE_PATH:-}" ]; then
    CANDIDATE="$(to_wsl_path "$VOICE_SAMPLE_PATH")"
    if [ -f "$CANDIDATE" ]; then
        VOICE_SAMPLE="$CANDIDATE"
    else
        echo "Warning: VOICE_SAMPLE_PATH in .env not found: $VOICE_SAMPLE_PATH"
    fi
fi

if [ -z "$VOICE_SAMPLE" ]; then
    for candidate in \
        "$SCRIPT_DIR/voice_sample.m4a" \
        "$SCRIPT_DIR/voice_sample.wav" \
        "$SCRIPT_DIR/../standalone_tts/voice_sample.m4a" \
        "$SCRIPT_DIR/../standalone_tts/voice_sample.wav"; do
        if [ -f "$candidate" ]; then
            VOICE_SAMPLE="$candidate"
            break
        fi
    done
fi

while [ -z "$VOICE_SAMPLE" ]; do
    echo ""
    read -r -p "Enter path to your voice sample (.m4a/.wav) [drag & drop file here]: " USER_INPUT
    [ -z "$USER_INPUT" ] && continue
    CANDIDATE="$(to_wsl_path "$USER_INPUT")"
    if [ -f "$CANDIDATE" ]; then
        VOICE_SAMPLE="$CANDIDATE"
        WIN_PATH="$(wslpath -w "$VOICE_SAMPLE")"
        if [ -f "$ENV_FILE" ] && grep -q '^VOICE_SAMPLE_PATH=' "$ENV_FILE"; then
            sed -i "s|^VOICE_SAMPLE_PATH=.*|VOICE_SAMPLE_PATH=$WIN_PATH|" "$ENV_FILE"
        else
            printf 'VOICE_SAMPLE_PATH=%s\n' "$WIN_PATH" >> "$ENV_FILE"
        fi
        echo "Saved VOICE_SAMPLE_PATH to .env: $WIN_PATH"
    else
        echo "File not found: $CANDIDATE"
    fi
done

VOICE_EXT="${VOICE_SAMPLE##*.}"
REMOTE_VOICE="/content/voice_sample.${VOICE_EXT,,}"

echo "[1/4] Checking Colab session '$SESSION' (will prompt Google OAuth on first run)..."
SESSIONS_OUT="$(colab sessions 2>&1 || true)"
if printf '%s\n' "$SESSIONS_OUT" | grep -q "^\[$SESSION\]"; then
    echo "      Reusing active session '$SESSION'."
else
    echo "      Creating new $GPU GPU session '$SESSION'..."
    colab new -s "$SESSION" --gpu "$GPU"
fi

echo "[2/4] Installing Colab Python dependencies..."
colab install -s "$SESSION" -r "$SCRIPT_DIR/requirements-colab.txt"

echo "[3/4] Uploading colab_server.py and $(basename "$VOICE_SAMPLE") -> $REMOTE_VOICE..."
colab upload -s "$SESSION" "$SCRIPT_DIR/colab_server.py" /content/colab_server.py
colab upload -s "$SESSION" "$VOICE_SAMPLE" "$REMOTE_VOICE"

echo "[4/4] Starting Qwen3-TTS server & tunnel on Colab (keep this window open)..."
echo "      Once ready, .colab_url will be updated automatically."
echo ""

EXEC_ENV_ARGS=(--env "VOICE_SAMPLE_PATH=$REMOTE_VOICE")
if [ -n "${VOICE_REF_TEXT:-}" ]; then
    EXEC_ENV_ARGS+=(--env "VOICE_REF_TEXT=$VOICE_REF_TEXT")
fi

colab exec -s "$SESSION" --timeout 0 "${EXEC_ENV_ARGS[@]}" -f "$SCRIPT_DIR/colab_launch_remote.py" 2>&1 | while IFS= read -r line; do
    printf '%s\n' "$line"
    if [[ "$line" =~ PUBLIC\ COLAB\ URL:\ (https://[a-zA-Z0-9.-]+\.loca\.lt) ]]; then
        url="${BASH_REMATCH[1]}"
        printf '%s\n' "$url" > "$SCRIPT_DIR/.colab_url"
        echo ""
        echo "[LOCAL] Saved Colab URL to .colab_url: $url"
        echo "[LOCAL] You can now run run.bat on Windows to generate TTS!"
        echo ""
    fi
done
