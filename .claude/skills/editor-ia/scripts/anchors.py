#!/usr/bin/env python3
"""Map master-time anchors to final-timeline times (for overlay retiming).

Overlay moments (title cards, stat chips, CTA) are authored as MASTER-time
anchors (the word they respond to). After every cut-list change, rerun this to
get their new final-time positions, then patch the composition's data-start
values and tween times. Anchors that fall inside a cut snap to the start of
the next kept segment.

usage: anchors.py --project <dir> --anchors '{"s1": 238.78, "cta": 1838.54}'
   or: anchors.py --project <dir> --anchors-file anchors.json
Also prints the layout windows and total duration.
"""
import argparse
import json

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--anchors", default=None)
ap.add_argument("--anchors-file", default=None)
args = ap.parse_args()

cuts = json.load(open(f"{args.project}/analysis/final_cuts_quantized.json"))


def m2f(mt):
    for sg in cuts:
        if sg["ms"] <= mt <= sg["me"]:
            return round(sg["fs"] + (mt - sg["ms"]), 2)
    for sg in cuts:
        if sg["ms"] > mt:
            return round(sg["fs"], 2)
    return round(cuts[-1]["fs"] + cuts[-1]["dur"], 2)


anchors = {}
if args.anchors:
    anchors = json.loads(args.anchors)
elif args.anchors_file:
    anchors = json.load(open(args.anchors_file))
print(json.dumps({k: m2f(v) for k, v in anchors.items()}, indent=0))

wins = json.load(open(f"{args.project}/analysis/layout_windows.json"))
print("layout windows:")
for w in wins:
    print(f"  {w['layout']}: {w['s']} -> {w['e']}")
print("total:", round(cuts[-1]["fs"] + cuts[-1]["dur"], 3))
