from __future__ import annotations

import argparse
import json
import sys
import time

from hiring.container import build_container, get_container
from hiring.core.config import get_settings
from hiring.core.logging import configure_logging
from hiring.db import get_database, set_database, Database
from hiring.seed import DEMO_PASSWORD, seed


def _json(data: object) -> str:
    return json.dumps(data, indent=2, default=str)


def cmd_init(_args: argparse.Namespace) -> int:
    db = get_database()
    db.create_all()
    print("schema created at", db.url)
    return 0


def cmd_seed(_args: argparse.Namespace) -> int:
    db = get_database()
    db.create_all()
    result = seed(db, get_settings())
    print(_json(result))
    if result.get("status") == "seeded":
        print(f"\nLogin: recruiter@acme.example / {DEMO_PASSWORD}")
    return 0


def cmd_reset(_args: argparse.Namespace) -> int:
    db = get_database()
    db.drop_all()
    db.create_all()
    result = seed(db, get_settings())
    print(_json(result))
    print(f"\nLogin: recruiter@acme.example / {DEMO_PASSWORD}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "hiring.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info" if settings.app.env != "dev" else "warning",
    )
    return 0


def cmd_worker(_args: argparse.Namespace) -> int:
    container = get_container()
    container.scheduler.start()
    print("worker running; ctrl-c to stop")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        container.scheduler.stop()
    return 0


def cmd_simulate(args: argparse.Namespace) -> int:
    from hiring.simulation import run_scenario

    settings = get_settings()
    db = get_database()
    db.create_all()
    seed(db, settings)
    container = build_container(settings=settings, db=db)
    summary = run_scenario(
        container, org_id=args.org, requisition_id=args.requisition, shortlist_size=args.shortlist
    )
    print(_json(summary))
    return 0


def cmd_check(_args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from hiring.domain.models import WorkflowRun

    db = get_database()
    with db.session() as s:
        runs = list(s.scalars(select(WorkflowRun)))
    for run in runs:
        print(f"{run.id}  {run.definition_key:<24} {run.status:<18} node={run.current_node}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hiring", description="Agentic hiring platform CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="create the schema").set_defaults(func=cmd_init)
    sub.add_parser("seed", help="seed demo tenant data").set_defaults(func=cmd_seed)
    sub.add_parser("reset", help="drop, recreate and seed").set_defaults(func=cmd_reset)

    serve = sub.add_parser("serve", help="run the API")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8010)
    serve.add_argument("--reload", action="store_true")
    serve.set_defaults(func=cmd_serve)

    sub.add_parser("worker", help="run only the scheduler").set_defaults(func=cmd_worker)

    simulate = sub.add_parser("simulate", help="run the end-to-end simulated scenario")
    simulate.add_argument("--org", default="org_acme")
    simulate.add_argument("--requisition", default="req_java_bfsi")
    simulate.add_argument("--shortlist", type=int, default=3)
    simulate.set_defaults(func=cmd_simulate)

    sub.add_parser("check", help="print workflow run states").set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    configure_logging(get_settings().app.env)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
