from __future__ import annotations

import argparse
import json
from pathlib import Path

from .runner import Orchestrator
from .state import StateStore


def _dump_state(workspace: str | Path) -> None:
    state = StateStore(Path(workspace)).load_workflow_state()
    print(json.dumps(state.to_dict(), indent=2, ensure_ascii=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="orch", description="Live tmux-based multi-CLI orchestrator")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("manifest")

    status_parser = subparsers.add_parser("status")
    status_parser.add_argument("run_id", nargs="?")
    status_parser.add_argument("--workspace", default=".")

    attach_parser = subparsers.add_parser("attach")
    attach_parser.add_argument("identifier")
    attach_parser.add_argument("--workspace", default=".")

    input_parser = subparsers.add_parser("input")
    input_parser.add_argument("run_id")
    input_parser.add_argument("task_id")
    input_parser.add_argument("step_id")
    input_parser.add_argument("--text", required=True)
    input_parser.add_argument("--workspace", default=".")

    resume_parser = subparsers.add_parser("resume")
    resume_parser.add_argument("run_id", nargs="?")
    resume_parser.add_argument("--workspace", default=".")

    stop_parser = subparsers.add_parser("stop")
    stop_parser.add_argument("run_id", nargs="?")
    stop_parser.add_argument("--workspace", default=".")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    orchestrator = Orchestrator()

    if args.command == "run":
        state = orchestrator.run(args.manifest)
        print(json.dumps(state.to_dict(), indent=2, ensure_ascii=True))
        return 0 if state.status == "completed" else 1
    if args.command == "status":
        state = StateStore(Path(args.workspace)).load_workflow_state()
        if args.run_id and state.run_id != args.run_id:
            raise ValueError(f"active run {state.run_id!r} does not match {args.run_id!r}")
        print(json.dumps(state.to_dict(), indent=2, ensure_ascii=True))
        return 0
    if args.command == "attach":
        orchestrator.attach(args.workspace, args.identifier)
        return 0
    if args.command == "input":
        state = orchestrator.send_input(args.workspace, args.run_id, args.task_id, args.step_id, args.text)
        print(json.dumps(state.to_dict(), indent=2, ensure_ascii=True))
        return 0
    if args.command == "resume":
        state = orchestrator.resume(args.workspace, args.run_id)
        print(json.dumps(state.to_dict(), indent=2, ensure_ascii=True))
        return 0 if state.status == "completed" else 1
    if args.command == "stop":
        state = orchestrator.stop(args.workspace, args.run_id)
        print(json.dumps(state.to_dict(), indent=2, ensure_ascii=True))
        return 0
    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
