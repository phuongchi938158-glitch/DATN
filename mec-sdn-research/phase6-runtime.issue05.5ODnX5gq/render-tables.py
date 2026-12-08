"""Print the Issue 05 summary tables from the generated CSV evidence."""

import argparse
from collections import Counter
import csv
from pathlib import Path


def read(root, name):
    path = root / f"{name}.csv"
    if not path.exists():
        return []
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def describe(row, scale=1):
    if not row["median"]:
        return "—"
    low, middle, high = (float(row[key]) * scale for key in ("min", "median", "max"))
    return f"{middle:.2f} [{low:.2f}–{high:.2f}]"


def table(headers, rows):
    print("| " + " | ".join(headers) + " |")
    print("|" + "|".join("---" for _ in headers) + "|")
    for row in rows:
        print("| " + " | ".join(map(str, row)) + " |")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tables", type=Path)
    root = parser.parse_args().tables
    trials = read(root, "trials")
    valid = [row for row in trials if row["valid"] == "True"]
    recovery = {(r["profile"], r["policy"]): r for r in read(root, "recovery-dispersion")}
    dispersion = {(r["profile"], r["policy"], r["metric"]): r for r in read(root, "trial-dispersion")}
    pair_stats = {(r["profile"], r["baseline"], r["metric"]): r for r in read(root, "joint-dispersion")}
    decisions = read(root, "decisions")
    pairs = read(root, "joint-pairs")
    profiles = tuple(dict.fromkeys(row["profile"] for row in trials))
    policies = ("fixed", "compute", "network", "joint")

    print(f"**{len(valid)}/{len(trials)} trial hợp lệ.**")
    print()
    table(
        ("Profile", "Policy", "Hợp lệ / đã chạy", "Vi phạm SLA (%)", "Goodput (RPS)", "p95 HTTP (ms)",
         "Replica-s (có mẫu)", "Coverage (%)", "Phục hồi / tổng đợt", "Sau hội tụ đo được"),
        (
            (
                profile, policy,
                row["trials_valid"] + "/" + row["trials_recorded"],
                describe(row, 100),
                describe(dispersion[profile, policy, "goodput_rps"]),
                describe(dispersion[profile, policy, "p95_http_ms"]),
                describe(dispersion[profile, policy, "ready_replica_seconds_sampled"]),
                describe(dispersion[profile, policy, "replica_coverage_pct"]),
                f"{recovery[profile, policy]['n']}/{recovery[profile, policy]['episodes']}",
                dispersion[profile, policy, "recovery_seconds"]["n"],
            )
            for profile in profiles for policy in policies
            if (row := dispersion.get((profile, policy, "violation_ratio"))) is not None
        ),
    )
    print()
    print("### Chênh lệch ghép của joint")
    print()
    table(
        ("Profile", "So với", "Lượt ghép", "Cải thiện SLA (điểm %)", "Δ goodput (RPS)",
         "Thêm scale", "Thêm nới rate"),
        (
            (
                profile, policy, row["n"], describe(row),
                describe(pair_stats[profile, policy, "goodput_delta_rps"]),
                sum(p["joint_added_replica_actuator"] == "True" for p in pairs
                    if p["profile"] == profile and p["baseline"] == policy),
                sum(p["joint_added_rate_actuator"] == "True" for p in pairs
                    if p["profile"] == profile and p["baseline"] == policy),
            )
            for profile in profiles for policy in policies[:-1]
            if (row := pair_stats.get((profile, policy, "violation_improvement_pp"))) is not None
        ),
    )
    print()
    print("### Quyết định đã hội tụ của joint")
    print()
    table(
        ("Profile", "Lượt", "Pha / cửa sổ", "Replica đầu → quan sát", "Rate đầu → quan sát (kbit/s)",
         "Hội tụ từ đầu tải (s)", "Cửa sổ đủ sau hội tụ"),
        (
            (
                row["profile"], row["repetition"], row["phase"] + " / " + row["window"],
                row["replicas_before"] + " → " + row["replicas_observed"],
                row["rate_kbps_before"] + " → " + row["rate_kbps_observed"],
                f"{float(row['converged_from_load_s']):.2f}",
                row["full_windows_post_convergence"],
            )
            for row in decisions if row["policy"] == "joint" and row["status"] == "converged"
        ),
    )
    phase = {(r["phase"], r["policy"], r["metric"]): r for r in read(root, "phase-dispersion")
             if r["profile"] == "s4_dynamic"}
    if phase:
        print()
        print("### S4 theo pha tải")
        print()
        table(
            ("Pha", "Policy", "n", "Vi phạm SLA (%)", "Goodput (RPS)"),
            ((name, policy, phase[name, policy, "violation_ratio"]["n"],
              describe(phase[name, policy, "violation_ratio"], 100),
              describe(phase[name, policy, "goodput_rps"]))
             for name in ("low", "high", "return_to_low") for policy in policies),
        )
    if len(valid) < len(trials):
        print()
        print("Các lý do loại:", dict(Counter(row["exclusion_reasons"] for row in trials if row["valid"] != "True")))


if __name__ == "__main__":
    main()
