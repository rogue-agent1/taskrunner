#!/usr/bin/env python3
"""taskrunner - simple task runner from JSON taskfiles (like Make but simpler)."""

import argparse, sys, os, json, subprocess, time, re, shlex

DEFAULT_TASKFILE = "tasks.json"

def load_tasks(path):
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)

def resolve_vars(s, env):
    """Replace ${VAR} and $VAR patterns."""
    def repl(m):
        name = m.group(1) or m.group(2)
        return env.get(name, m.group(0))
    return re.sub(r'\$\{(\w+)\}|\$(\w+)', repl, s)

def run_task(tasks, name, env, ran=None, verbose=False):
    if ran is None:
        ran = set()
    if name in ran:
        return True
    
    task = tasks.get(name)
    if not task:
        print(f"  ❌ Unknown task: {name}")
        return False

    # Dependencies
    deps = task.get("deps", [])
    for dep in deps:
        if not run_task(tasks, dep, env, ran, verbose):
            return False

    # Condition
    condition = task.get("if")
    if condition:
        r = subprocess.run(condition, shell=True, capture_output=True)
        if r.returncode != 0:
            if verbose:
                print(f"  ⏭ {name}: condition failed, skipping")
            ran.add(name)
            return True

    # Run commands
    cmds = task.get("run", [])
    if isinstance(cmds, str):
        cmds = [cmds]

    desc = task.get("desc", "")
    print(f"  ▸ {name}" + (f" — {desc}" if desc else ""))

    task_env = {**os.environ, **env, **task.get("env", {})}
    workdir = task.get("dir", ".")
    t0 = time.time()

    for cmd in cmds:
        cmd = resolve_vars(cmd, task_env)
        if verbose:
            print(f"    $ {cmd}")
        r = subprocess.run(cmd, shell=True, env=task_env, cwd=workdir)
        if r.returncode != 0:
            if not task.get("ignore_error", False):
                print(f"  ❌ {name}: command failed (exit {r.returncode})")
                return False

    dt = time.time() - t0
    if verbose:
        print(f"    ✅ {dt:.2f}s")

    ran.add(name)
    return True

def cmd_run(args):
    taskfile = load_tasks(args.file)
    if not taskfile:
        print(f"  {args.file} not found")
        print(f"  Create one with: taskrunner init")
        return

    tasks = taskfile.get("tasks", {})
    env = taskfile.get("env", {})
    env.update({k: v for item in (args.env or []) for k, v in [item.split("=", 1)]})
    
    names = args.tasks or [taskfile.get("default", "")]
    if not names[0]:
        print("  No task specified and no default set")
        print(f"  Available: {', '.join(tasks.keys())}")
        return

    t0 = time.time()
    success = True
    for name in names:
        if not run_task(tasks, name, env, verbose=args.verbose):
            success = False
            break

    dt = time.time() - t0
    if success:
        print(f"\n  ✅ Done in {dt:.2f}s")
    else:
        print(f"\n  ❌ Failed after {dt:.2f}s")
        sys.exit(1)

def cmd_list(args):
    taskfile = load_tasks(args.file)
    if not taskfile:
        print(f"  {args.file} not found")
        return

    tasks = taskfile.get("tasks", {})
    default = taskfile.get("default", "")

    print(f"\n  Tasks ({len(tasks)}):\n")
    for name, task in sorted(tasks.items()):
        desc = task.get("desc", "")
        deps = task.get("deps", [])
        cmds = task.get("run", [])
        if isinstance(cmds, str):
            cmds = [cmds]
        
        marker = " ★" if name == default else ""
        print(f"  {name:<20} {desc}")
        if deps:
            print(f"  {'':>20} deps: {', '.join(deps)}")
        if args.verbose:
            for cmd in cmds:
                print(f"  {'':>20} $ {cmd}")
        print()

def cmd_init(args):
    """Create a sample tasks.json."""
    sample = {
        "default": "build",
        "env": {"APP_NAME": "myapp"},
        "tasks": {
            "clean": {
                "desc": "Remove build artifacts",
                "run": ["rm -rf dist/ build/ *.egg-info/"]
            },
            "lint": {
                "desc": "Run linter",
                "run": ["python3 -m py_compile *.py"]
            },
            "test": {
                "desc": "Run tests",
                "deps": ["lint"],
                "run": ["python3 -m pytest tests/ -v"],
                "ignore_error": True
            },
            "build": {
                "desc": "Build project",
                "deps": ["clean", "test"],
                "run": [
                    "echo Building ${APP_NAME}...",
                    "mkdir -p dist",
                    "echo 'Build complete'"
                ]
            },
            "deploy": {
                "desc": "Deploy to production",
                "deps": ["build"],
                "run": ["echo Deploying ${APP_NAME}..."],
                "if": "test -f dist/app.tar.gz"
            }
        }
    }
    path = args.file
    if os.path.exists(path):
        print(f"  {path} already exists")
        return
    with open(path, "w") as f:
        json.dump(sample, f, indent=2)
    print(f"  ✅ Created {path}")
    print(f"  Run: python3 taskrunner.py run")

def cmd_graph(args):
    """Show task dependency graph."""
    taskfile = load_tasks(args.file)
    if not taskfile:
        print(f"  {args.file} not found")
        return

    tasks = taskfile.get("tasks", {})
    print(f"\n  Task Graph:\n")

    def show(name, prefix="", visited=None):
        if visited is None:
            visited = set()
        task = tasks.get(name, {})
        desc = task.get("desc", "")
        marker = " (circular!)" if name in visited else ""
        print(f"  {prefix}{name}{marker}" + (f" — {desc}" if desc else ""))
        if name in visited:
            return
        visited.add(name)
        deps = task.get("deps", [])
        for i, dep in enumerate(deps):
            is_last = i == len(deps) - 1
            connector = "└── " if is_last else "├── "
            child_prefix = prefix + ("    " if is_last else "│   ")
            show(dep, prefix + connector, visited.copy())

    # Find root tasks (not depended on by others)
    all_deps = set()
    for task in tasks.values():
        all_deps.update(task.get("deps", []))
    roots = [n for n in tasks if n not in all_deps]
    if not roots:
        roots = list(tasks.keys())[:5]
    for root in roots:
        show(root)
        print()

def main():
    p = argparse.ArgumentParser(description="Simple task runner")
    sp = p.add_subparsers(dest="cmd")

    r = sp.add_parser("run", help="Run task(s)")
    r.add_argument("tasks", nargs="*")
    r.add_argument("-f", "--file", default=DEFAULT_TASKFILE)
    r.add_argument("-e", "--env", action="append", help="VAR=value")
    r.add_argument("-v", "--verbose", action="store_true")
    r.set_defaults(func=cmd_run)

    l = sp.add_parser("list", help="List tasks")
    l.add_argument("-f", "--file", default=DEFAULT_TASKFILE)
    l.add_argument("-v", "--verbose", action="store_true")
    l.set_defaults(func=cmd_list)

    i = sp.add_parser("init", help="Create sample taskfile")
    i.add_argument("-f", "--file", default=DEFAULT_TASKFILE)
    i.set_defaults(func=cmd_init)

    g = sp.add_parser("graph", help="Show dependency graph")
    g.add_argument("-f", "--file", default=DEFAULT_TASKFILE)
    g.set_defaults(func=cmd_graph)

    args = p.parse_args()
    if not args.cmd:
        p.print_help()
        sys.exit(1)
    args.func(args)

if __name__ == "__main__":
    main()
