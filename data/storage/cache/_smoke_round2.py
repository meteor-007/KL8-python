# -*- coding: utf-8 -*-
import re
import inspect


def latest_period():
    from backend.utils.paths import data_path

    p = data_path("kl8_history_final.txt")
    last = None
    with open(p, "r", encoding="utf-8") as f:
        for line in f:
            m = re.search(r"period:(\d+)", line)
            if m:
                last = int(m.group(1))
                break
    return last


def main():
    lp = latest_period()
    target = lp + 1
    print("latest", lp, "target", target)
    tests = []

    try:
        from backend.modules.unified_brain.unified_brain import UnifiedDecisionBrain

        res = UnifiedDecisionBrain().solve_period(target)
        d = res.to_dict() if hasattr(res, "to_dict") else res
        tests.append(
            (
                "unified_brain",
                "OK",
                f"gold={d.get('gold_single')} top5={d.get('top5')} barrier={d.get('enable_hard_barrier')}",
            )
        )
    except Exception as e:
        tests.append(("unified_brain", "FAIL", f"{type(e).__name__}: {e}"[:220]))

    try:
        from backend.modules.sixteen.run_daily import run_sixteen_pipeline

        try:
            r = run_sixteen_pipeline(target_period=target)
        except TypeError:
            r = run_sixteen_pipeline()
        keys = list(r.keys())[:8] if isinstance(r, dict) else type(r).__name__
        tests.append(("sixteen", "OK", str(keys)[:120]))
    except Exception as e:
        tests.append(("sixteen", "FAIL", f"{type(e).__name__}: {e}"[:220]))

    try:
        from backend.modules.formula_jingle.jingle_cross_validator import cross_validate_jingle

        r = cross_validate_jingle([1, 2, 3, 5, 8], str(target))
        tests.append(("jingle_cross", "OK", str({k: r.get(k) for k in list(r)[:6]})[:180]))
    except Exception as e:
        tests.append(("jingle_cross", "FAIL", f"{type(e).__name__}: {e}"[:200]))

    try:
        from backend.modules.gold_pick2.gold_pick2_engine import cross_validate_pick2_picks

        flags = cross_validate_pick2_picks(".", 5, 34, [])
        tests.append(("gold_pick2_cross", "OK", str(flags.get("safety_audit"))))
    except Exception as e:
        tests.append(("gold_pick2_cross", "FAIL", f"{type(e).__name__}: {e}"[:200]))

    try:
        from backend.modules.aggregation.consensus_engine import ConsensusEngine

        ce = ConsensusEngine()
        out = None
        if hasattr(ce, "run"):
            out = ce.run(str(target))
        elif hasattr(ce, "build_consensus"):
            out = ce.build_consensus(str(target))
        else:
            meth = [m for m in dir(ce) if "run" in m.lower() or "build" in m.lower()]
            tests.append(("agg_methods", "INFO", str(meth)))
        if out is not None:
            tests.append(
                (
                    "aggregation",
                    "OK",
                    f"mode={out.get('mode')} pool={out.get('pool') or out.get('primary_pool')}",
                )
            )
    except Exception as e:
        tests.append(("aggregation", "FAIL", f"{type(e).__name__}: {e}"[:220]))

    try:
        from backend.modules.point_omission.run_daily import run_point_omission_pipeline

        r = run_point_omission_pipeline(allow_fetch=False, do_backtest=False, verbose=False)
        tests.append(("point_omission", "OK", f"top5={r.get('top5')}"))
    except Exception as e:
        tests.append(("point_omission", "FAIL", f"{type(e).__name__}: {e}"[:200]))

    try:
        from backend.modules.point_omission.service import PointOmissionServiceMixin  # noqa: F401

        tests.append(("po_service", "OK", "imported"))
    except Exception as e:
        tests.append(("po_service", "FAIL", str(e)[:160]))

    for t in tests:
        print("---")
        print(t)


if __name__ == "__main__":
    main()
