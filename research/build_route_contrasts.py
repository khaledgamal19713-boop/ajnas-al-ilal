#!/usr/bin/env python3
"""Build source-linked, algorithmic comparisons between routes in each meaning group.

This exposes ordered narrator-chain differences for review. A meaning group is
only a source grouping unit: the output is not an illal verdict or proof that
two routes describe one historical event.
"""
import argparse
import json
from collections import Counter
from pathlib import Path


def narrator_chain(route):
    members = route.get("narrators_source_order") or []
    out = []
    for member in sorted(members, key=lambda x: int(x.get("pos") or 0)):
        if int(member.get("pos") or 0) <= 0:
            continue
        rawi_id = member.get("rawi_id")
        if rawi_id is not None:
            out.append(int(rawi_id))
    return out


def lcs_matches(left, right):
    """Return deterministic (left_index, right_index) LCS match coordinates."""
    n, m = len(left), len(right)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            if left[i] == right[j]:
                dp[i][j] = 1 + dp[i + 1][j + 1]
            else:
                dp[i][j] = max(dp[i + 1][j], dp[i][j + 1])
    matches = []
    i = j = 0
    while i < n and j < m:
        if left[i] == right[j] and dp[i][j] == 1 + dp[i + 1][j + 1]:
            matches.append((i, j))
            i += 1
            j += 1
        elif dp[i + 1][j] >= dp[i][j + 1]:
            i += 1
        else:
            j += 1
    return matches


def difference_events(left, right, matches):
    anchors = [(-1, -1)] + matches + [(len(left), len(right))]
    events = []
    for (li, ri), (ln, rn) in zip(anchors, anchors[1:]):
        left_ids = left[li + 1:ln]
        right_ids = right[ri + 1:rn]
        if left_ids or right_ids:
            events.append({
                "after_shared_narrator_id": left[li] if li >= 0 else None,
                "before_shared_narrator_id": left[ln] if ln < len(left) else None,
                "baseline_only_ids": left_ids,
                "comparison_only_ids": right_ids,
            })
    return events


def narrator_details(route):
    """Preserve source-provided narrator metadata for expert inspection."""
    members = route.get("narrators_source_order") or []
    out = []
    for member in sorted(members, key=lambda x: int(x.get("pos") or 0)):
        if int(member.get("pos") or 0) <= 0 or member.get("rawi_id") is None:
            continue
        out.append({
            "position": int(member.get("pos") or 0),
            "narrator_id": int(member["rawi_id"]),
            "name": member.get("name"),
            "nickname": member.get("nickname"),
            "rank": member.get("rank"),
            "tabaka": member.get("tabaka"),
            "has_tadlis": member.get("has_tadlis"),
            "has_ikhtilat": member.get("has_ikhtilat"),
            "is_stub": member.get("is_stub"),
        })
    return out


def route_ref(route):
    loc = route.get("source_locator") or {}
    return {
        "sanad_id": route.get("sanad_id"),
        "book_id": loc.get("book_id", route.get("book_id")),
        "book_name": route.get("book_name"),
        "hadith_id": loc.get("hadith_id", route.get("hadith_id")),
        "hadith_number": loc.get("hadith_number", route.get("no_inbook")),
        "page_number": loc.get("page_number", route.get("page_no")),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--limit", type=int, default=0, help="0 = all routes")
    a = p.parse_args()
    if not a.input.is_file():
        p.error("Input route JSONL not found")

    # First pass: choose the first source-ordered route as a stable group anchor.
    anchors = {}
    groups_seen = set()
    routes_seen = 0
    empty_chains = 0
    with a.input.open(encoding="utf-8") as src:
        for line in src:
            if not line.strip():
                continue
            route = json.loads(line)
            routes_seen += 1
            if a.limit and routes_seen > a.limit:
                break
            gid = route.get("selected_group_id")
            if gid is None:
                continue
            groups_seen.add(gid)
            chain = narrator_chain(route)
            if not chain:
                empty_chains += 1
                continue
            anchors.setdefault(gid, (route, chain))

    a.output.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    event_count = 0
    groups_with_contrasts = set()
    with a.input.open(encoding="utf-8") as src, a.output.open("w", encoding="utf-8") as out:
        for line in src:
            if not line.strip():
                continue
            route = json.loads(line)
            counts["routes_scanned_second_pass"] += 1
            if a.limit and counts["routes_scanned_second_pass"] > a.limit:
                break
            gid = route.get("selected_group_id")
            if gid not in anchors:
                continue
            anchor, left = anchors[gid]
            right = narrator_chain(route)
            if route.get("sanad_id") == anchor.get("sanad_id"):
                continue
            if not right:
                counts["empty_comparison_chains"] += 1
                continue
            if left == right:
                counts["identical_chain_pairs"] += 1
                continue
            matches = lcs_matches(left, right)
            events = difference_events(left, right, matches)
            event_count += len(events)
            row = {
                "pair_id": f"group-{gid}-sanad-{anchor.get('sanad_id')}-vs-{route.get('sanad_id')}",
                "group_id": gid,
                "candidate_type": "source_group_route_contrast",
                "alignment_method": "deterministic_longest_common_subsequence",
                "baseline_route": route_ref(anchor),
                "comparison_route": route_ref(route),
                "baseline_narrator_ids": left,
                "comparison_narrator_ids": right,
                "baseline_chain_source_metadata": narrator_details(anchor),
                "comparison_chain_source_metadata": narrator_details(route),
                "shared_ordered_narrator_ids": [left[i] for i, _ in matches],
                "difference_events": events,
                "source_refs": [
                    f"hadith-kg.db/sanad/{anchor.get('sanad_id')}",
                    f"hadith-kg.db/sanad/{route.get('sanad_id')}",
                ],
                "supervision_status": "algorithmic_alignment_from_source_chains",
                "warning": (
                    "اختلاف وصفي بين سلسلتين في مجموعة المصدر؛ لا يثبت علة، "
                    "ولا يثبت اتحاد الواقعة، ولا يحدد المحفوظ أو الراجح."
                ),
            }
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            counts["different_chain_pairs_emitted"] += 1
            groups_with_contrasts.add(gid)

    report = {
        "input": str(a.input),
        "output": a.output.name,
        "routes_seen_first_pass": routes_seen,
        "groups_seen": len(groups_seen),
        "groups_with_anchor_chain": len(anchors),
        "empty_anchor_chains": empty_chains,
        "different_chain_pairs_emitted": counts["different_chain_pairs_emitted"],
        "groups_with_contrasts": len(groups_with_contrasts),
        "identical_chain_pairs_skipped": counts["identical_chain_pairs"],
        "empty_comparison_chains_skipped": counts["empty_comparison_chains"],
        "difference_events_emitted": event_count,
        "alignment": "LCS over ordered source narrator IDs; no learned judgment",
        "supervision": "algorithmic alignment; not human-adjudicated",
        "limitations": [
            "The first route by source scan order is only a comparison anchor, not a preferred route.",
            "Meaning-group membership does not prove one historical event or one hadith origin.",
            "Differences are descriptive candidates, not evidence of an illah by themselves.",
            "No narrator identity merge, narrator grading, or hadith authenticity judgment is performed.",
        ],
    }
    a.output.with_suffix(a.output.suffix + ".report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
