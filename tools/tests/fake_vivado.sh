#!/bin/bash
echo "$*" >> "$FAKE_VIVADO_LOG"
exit "${FAKE_VIVADO_RC:-0}"
