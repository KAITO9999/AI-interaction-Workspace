#!/bin/sh
set -eu

SOURCE_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
SHARE_DIR=${AGENTKIT_QUALITY_HOME:-"$HOME/.local/share/agentkit-quality"}
BIN_DIR=${AGENTKIT_BIN_DIR:-"$HOME/.local/bin"}
MAX_BYTES=$((3 * 1024 * 1024))

for file in agentkit_quality.py agentkit_process.py; do
    if [ ! -f "$SOURCE_DIR/$file" ]; then
        echo "ERROR: $file not found beside installer" >&2
        exit 1
    fi
done
SCRIPT_SIZE=$(wc -c < "$SOURCE_DIR/agentkit_quality.py" | tr -d ' ')
PROCESS_SIZE=$(wc -c < "$SOURCE_DIR/agentkit_process.py" | tr -d ' ')
SIZE=$((SCRIPT_SIZE + PROCESS_SIZE))
if [ "$SIZE" -gt "$MAX_BYTES" ]; then
    echo "ERROR: combined payload is $SIZE bytes; limit is $MAX_BYTES bytes" >&2
    exit 1
fi
if [ -e "$SHARE_DIR/agentkit_quality.py" ] || [ -e "$SHARE_DIR/agentkit_process.py" ] || [ -e "$BIN_DIR/agentkit-quality" ]; then
    echo "ERROR: installation target already exists; refusing to overwrite: $SHARE_DIR / $BIN_DIR/agentkit-quality" >&2
    exit 1
fi

mkdir -p "$SHARE_DIR" "$BIN_DIR"
STAGE="$SHARE_DIR/.stage.$$"
mkdir "$STAGE"
cleanup() { rm -rf "$STAGE"; }
trap cleanup EXIT HUP INT TERM
cp "$SOURCE_DIR/agentkit_quality.py" "$STAGE/agentkit_quality.py"
cp "$SOURCE_DIR/agentkit_process.py" "$STAGE/agentkit_process.py"
chmod 755 "$STAGE/agentkit_quality.py"
chmod 644 "$STAGE/agentkit_process.py"
mv "$STAGE/agentkit_quality.py" "$SHARE_DIR/agentkit_quality.py"
mv "$STAGE/agentkit_process.py" "$SHARE_DIR/agentkit_process.py"
rmdir "$STAGE"
trap - EXIT HUP INT TERM
cat > "$BIN_DIR/agentkit-quality" <<EOF
#!/bin/sh
set -eu
exec python3 "$SHARE_DIR/agentkit_quality.py" "\$@"
EOF
chmod 755 "$BIN_DIR/agentkit-quality"
printf 'Installed agentkit-quality (%s bytes, including shared process runner) to %s\n' "$SIZE" "$SHARE_DIR"
printf 'Command: %s/agentkit-quality --help\n' "$BIN_DIR"
