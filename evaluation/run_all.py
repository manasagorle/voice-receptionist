"""
Runs both eval layers: test_booking_flow.py (deterministic backend
correctness, always runs) and evaluator.py (conversational layer against
the deployed agent, runs if Vapi credentials are present). Writes a
timestamped report to evaluation/results/.

Run from evaluation/:  python run_all.py
"""

import sys
from datetime import datetime

import evaluator
import test_booking_flow


def main() -> int:
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    out_path = f"results/eval_run_{timestamp}.md"

    backend_exit = test_booking_flow.main()
    print("\n")
    convo_exit = evaluator.main()

    combined_text = test_booking_flow.console.export_text() + "\n\n" + evaluator.console.export_text()

    with open(out_path, "w") as f:
        f.write(f"# Eval Run — {timestamp}\n\n")
        f.write("```\n")
        f.write(combined_text)
        f.write("\n```\n")

    print(f"\nFull report written to {out_path}")
    return max(backend_exit, convo_exit)


if __name__ == "__main__":
    sys.exit(main())
    