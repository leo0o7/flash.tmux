#!/usr/bin/env python3
import argparse
import sys


def parse_args(argv):
    parser = argparse.ArgumentParser(description="flash.tmux copy-mode motion")
    parser.add_argument("--pane", required=True)
    parser.add_argument("--labels", required=True)
    parser.add_argument("--pane-in-mode", required=True)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)

    if args.pane_in_mode != "1":
        print("flash.tmux: not in copy-mode; no-op", file=sys.stderr)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
