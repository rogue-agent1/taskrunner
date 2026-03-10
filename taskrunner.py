#!/usr/bin/env python3
"""taskrunner - Simple task runner from a YAML-like config.

One file. Zero deps. Run tasks by name.

Usage:
  taskrunner.py list                    → list available tasks
  taskrunner.py run build               → run the 'build' task
  taskrunner.py run test --dry-run      → show what would run
  taskrunner.py init                    → create example Taskfile

Taskfile format (tasks.json):
  {"tasks":{"build":{"cmd":"echo building","desc":"Build project"},
   "test":{"cmd":["pytest","echo done"],"deps":["build"]}}}
"""

import argparse
import json
import os
import subprocess
import sys
import time

TASKFILE = "tasks.json"

EXAMPLE = {
    "tasks": {
        "build": {
            "cmd": "echo 'Building...'",
            "desc": "Build the project",
        },
        "test": {
            "cmd": ["echo 'Running tests...'", "echo 'All passed!'"],
            "desc": "Run tests",
            "deps": ["build"],
        },
        "clean": {
            "cmd": "echo 'Cleaning...'",
            "desc": "Clean build artifacts",
        },
        "deploy": {
            "cmd": "echo 'Deploying...'",
            "desc": "Deploy to production",
            "deps": ["build", "test"],
            "env": {"NODE_ENV": "production"},
        },
    }
}


def load_tasks(path: str = TASKFILE) -> dict:
    with open(path) as f:
        return json.load(f)


def resolve_deps(tasks: dict, name: str, resolved: list = None, seen: set = None):
    if resolved is None:
        resolved = []
    if seen is None:
        seen = set()
    if name in seen:
        return resolved
    seen.add(name)
    task = tasks.get(name, {})
    for dep in task.get("deps", []):
        resolve_deps(tasks, dep, resolved, seen)
    if name not in resolved:
        resolved.append(name)
    return resolved


def run_task(tasks: dict, name: str, dry_run: bool = False, verbose: bool = False) -> int:
    order = resolve_deps(tasks, name)

    for task_name in order:
        task = tasks.get(task_name)
        if not task:
            print(f"  ❌ Unknown task: {task_name}", file=sys.stderr)
            return 1

        cmds = task.get("cmd", [])
        if isinstance(cmds, str):
            cmds = [cmds]

        env = os.environ.copy()
        env.update(task.get("env", {}))

        for cmd in cmds:
            if dry_run:
                print(f"  [dry-run] {task_name}: {cmd}")
                continue

            if verbose:
                print(f"  [{task_name}] {cmd}")

            start = time.monotonic()
            r = subprocess.run(cmd, shell=True, env=env)
            elapsed = time.monotonic() - start

            if r.returncode != 0:
                print(f"  ❌ {task_name} failed (exit {r.returncode}, {elapsed:.1f}s)", file=sys.stderr)
                return r.returncode

            if verbose:
                print(f"  ✅ {task_name} ({elapsed:.1f}s)")

    return 0


def cmd_list(args):
    try:
        config = load_tasks()
    except FileNotFoundError:
        print(f"No {TASKFILE} found. Run 'taskrunner.py init' to create one.")
        return 1

    tasks = config.get("tasks", {})
    if not tasks:
        print("No tasks defined")
        return

    for name, task in tasks.items():
        desc = task.get("desc", "")
        deps = ", ".join(task.get("deps", []))
        deps_str = f" (deps: {deps})" if deps else ""
        print(f"  {name:20s} {desc}{deps_str}")


def cmd_run(args):
    try:
        config = load_tasks()
    except FileNotFoundError:
        print(f"No {TASKFILE} found.", file=sys.stderr)
        return 1

    tasks = config.get("tasks", {})
    return run_task(tasks, args.name, args.dry_run, args.verbose)


def cmd_init(args):
    if os.path.exists(TASKFILE) and not args.force:
        print(f"{TASKFILE} already exists (use --force)")
        return 1
    with open(TASKFILE, "w") as f:
        json.dump(EXAMPLE, f, indent=2)
    print(f"✅ Created {TASKFILE} with example tasks")


def main():
    p = argparse.ArgumentParser(description="Simple task runner")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("list").set_defaults(func=cmd_list)

    s = sub.add_parser("run")
    s.add_argument("name")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("init")
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_init)

    args = p.parse_args()
    if not args.cmd:
        p.print_help()
        return 1
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
