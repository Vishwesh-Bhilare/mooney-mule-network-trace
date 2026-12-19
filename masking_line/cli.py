"""python -m masking_line <command>

  mask     BANK   raw CSV -> masked CSV + manifest + encrypted vault
  analyse  TRACE  masked CSV -> masked report          (no vault access)
  unmask   BANK   masked report + vault -> real report
  plans           show which mode a monthly volume falls into, and the indicative price
  demo            end-to-end on generated sample data (proves the round trip)

Passphrase: env TRACE_VAULT_PASSPHRASE, else prompted. Never pass it on the command line.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import tempfile
from pathlib import Path

from business_model import plans
from masking_line import jobs
from masking_line.vault import VaultError, check_passphrase


def _passphrase(confirm: bool) -> str:
    p = os.environ.get("TRACE_VAULT_PASSPHRASE") or getpass.getpass("Vault passphrase: ")
    if confirm and not os.environ.get("TRACE_VAULT_PASSPHRASE"):
        if getpass.getpass("Repeat passphrase: ") != p:
            raise VaultError("passphrases do not match")
    check_passphrase(p)
    return p


def cmd_mask(a):
    m = jobs.mask_file(a.input, a.out_dir, _passphrase(confirm=True), a.vault, a.monthly_tx)
    mk = m["masking"]
    print(f"job {m['job_id']}: {mk['rows_in']:,} rows in, {mk['rows_out']:,} out")
    print(f"  tokenised: {mk['tokenised']}   dropped columns: {mk['dropped_columns'] or 'none'}")
    print(f"  leak check: {'PASSED' if mk['leak_check']['passed'] else 'FAILED'}")
    print(f"  quote: {m['business']['quote']['price']} (band {m['business']['quote']['band']}, indicative)")
    print(f"  SEND TO TRACE : {Path(a.out_dir) / jobs.MASKED_CSV}  (+ {jobs.MANIFEST})")
    print(f"  KEEP AT BANK  : {m['vault_path']}  (never send; without it nobody can un-mask)")


def cmd_analyse(a):
    manifest = json.loads((Path(a.masked).parent / jobs.MANIFEST).read_text())
    r = jobs.analyse_file(a.masked, a.out_dir, manifest["job_id"])
    s = r["report"]["summary"]
    print(f"job {manifest['job_id']}: {s['networks_flagged']} networks flagged; report in {a.out_dir}/{jobs.REPORT_MASKED}.(json|md)")


def cmd_unmask(a):
    r = jobs.unmask_report_file(a.report, a.vault, _passphrase(confirm=False), a.out_dir)
    print(f"job {r['job_id']}: {r['tokens_replaced']:,} tokens replaced -> {a.out_dir}/{jobs.REPORT_REAL}.(json|md)")


def cmd_plans(a):
    print(json.dumps(plans.plan_for(a.monthly_tx), indent=1, ensure_ascii=False))


def cmd_demo(a):
    from masking_line.demo import run_demo
    run_demo(Path(a.out_dir) if a.out_dir else Path(tempfile.mkdtemp(prefix="trace_masking_demo_")))


def main(argv=None):
    p = argparse.ArgumentParser(prog="masking_line", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    m = sp.add_parser("mask"); m.add_argument("--input", required=True); m.add_argument("--out-dir", required=True)
    m.add_argument("--vault", help="vault path (default OUT_DIR/vault.enc; put it OUTSIDE anything you upload)")
    m.add_argument("--monthly-tx", type=int, help="bank's declared monthly transaction volume (for mode routing)")
    m.set_defaults(fn=cmd_mask)
    an = sp.add_parser("analyse"); an.add_argument("--masked", required=True); an.add_argument("--out-dir", required=True)
    an.set_defaults(fn=cmd_analyse)
    u = sp.add_parser("unmask"); u.add_argument("--report", required=True); u.add_argument("--vault", required=True)
    u.add_argument("--out-dir", required=True); u.set_defaults(fn=cmd_unmask)
    pl = sp.add_parser("plans"); pl.add_argument("--monthly-tx", type=int, required=True); pl.set_defaults(fn=cmd_plans)
    d = sp.add_parser("demo"); d.add_argument("--out-dir"); d.set_defaults(fn=cmd_demo)
    a = p.parse_args(argv)
    try:
        a.fn(a)
    except (VaultError, ValueError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0
