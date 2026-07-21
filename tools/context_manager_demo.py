"""Visible, hardware-free proof that `with MX11Printer(...) as p:` releases the
device correctly — even when the body raises mid-print.

It drives the real MX11Printer facade against the in-memory FakeTransport and
narrates the observable connection state at every step, so a human can SEE the
guarantee the unit tests assert:

    1. entering the `with` block connects the transport;
    2. a normal exit disconnects and releases the loop;
    3. an error inside the block PROPAGATES, yet the transport still ends
       disconnected (no half-connected printer left behind).

Run it as many times as you like; it needs no printer:

    python tools/context_manager_demo.py

Exit code 0 means every guarantee held; 1 means one was violated.
"""
import sys
from pathlib import Path

# Make the package importable when run directly from tools/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mx11.printer import MX11Printer  # noqa: E402
from mx11.transport import FakeTransport  # noqa: E402

PASS = "PASS"
FAIL = "FAIL"


def _check(label: str, condition: bool, failures: list) -> None:
    mark = PASS if condition else FAIL
    print(f"  [{mark}] {label}")
    if not condition:
        failures.append(label)


def scenario_normal_exit(failures: list) -> None:
    print("\nScenario 1 - normal use (no error):")
    transport = FakeTransport()
    facade = MX11Printer(transport=transport, chunk_delay=0)
    print(f"  before with: transport.connected = {transport.connected}")
    with facade as p:
        _check("inside block, transport is connected", transport.connected is True, failures)
        _check("`as p` yields the facade", p is facade, failures)
    print(f"  after with:  transport.connected = {transport.connected}")
    _check("after normal exit, transport is disconnected", transport.connected is False, failures)
    _check("after normal exit, the event loop is released", facade._loop.is_closed(), failures)


def scenario_body_raises(failures: list) -> None:
    print("\nScenario 2 - the body raises mid-block (the real test):")
    transport = FakeTransport()
    facade = MX11Printer(transport=transport, chunk_delay=0)
    propagated = False
    try:
        with facade:
            print(f"  inside block: transport.connected = {transport.connected}")
            raise RuntimeError("simulated print failure")
    except RuntimeError as exc:
        propagated = True
        print(f"  caught outside: {exc!r}")
    print(f"  after with:  transport.connected = {transport.connected}")
    _check("the error PROPAGATED out of the block", propagated, failures)
    _check("despite the error, transport is disconnected", transport.connected is False, failures)
    _check("despite the error, the event loop is released", facade._loop.is_closed(), failures)


def main() -> int:
    print("=" * 64)
    print("MX11Printer context-manager proof (FakeTransport, no hardware)")
    print("=" * 64)
    failures: list = []
    scenario_normal_exit(failures)
    scenario_body_raises(failures)

    print("\n" + "-" * 64)
    if failures:
        print(f"RESULT: {FAIL} - {len(failures)} guarantee(s) violated:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("RESULT: PASS - every context-manager guarantee held.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
