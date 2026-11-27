#!/usr/bin/env bash
exec bash "$(dirname -- "${BASH_SOURCE[0]}")/avian_flu/run_build.sh" genome "$@"
