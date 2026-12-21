"""Network-disabled end-to-end synthetic rehearsal."""

import random
from unittest.mock import patch

from .design import atomic, check, instance
from .engine import run, step
from .fixtures import shadow
from .journal import create, opened
from .report import report


def dry(name):
    with patch(
        "socket.socket.connect", side_effect=AssertionError("network disabled")
    ) as network:
        seal = create("mock", name)
        with opened("mock", name, seal) as db:

            def interrupted(body):
                raise KeyboardInterrupt

            try:
                step(db, db.slots[0], interrupted)
            except KeyboardInterrupt:
                pass
        with opened("mock", name, seal) as db:
            called = []

            def mock(wire):
                i = len(db.order)
                s = db.slots[i - 1]
                called.append(s["slot"])
                if i == 2:
                    return dict(failure="transport_failure")
                if i == 3:
                    return dict(text="{", finish="length", completion=8192)
                if i == 4:
                    return dict(text="not JSON", finish="stop")
                if i < 10:
                    a = db.frame[s["g"]][0].copy()
                    if i == 5:
                        a["capacity"] = [1] * 20
                    if i in (6, 7):
                        a = shadow(s["g"], random.Random(80 + i))[0]
                    return dict(text=instance(a), finish="stop")
                if i <= 12:
                    return dict(
                        text='{"demand":' + str(db.frame[s["g"]][2]["demand"]) + "}",
                        finish="stop",
                    )
                return dict(text="{}", finish="stop")

            for expected in ("ambiguous", "transport_failure", None):
                try:
                    run(db, mock, review=expected != "ambiguous")
                except ValueError as exc:
                    if not expected or expected not in str(exc):
                        raise
                else:
                    check(expected is None, "missed simulated incident")
            check(
                called == db.order[1:] and len(called) == 2267 and not network.called,
                "mock isolation",
            )
            result = report(db, confirm=True, export=True)
            result.update(
                network_calls=0,
                ambiguous_consumed=1,
                simulated_cutoff=8192,
                transport_failures=1,
            )
            atomic(db.root / "rehearsal.json", result)
            return result
