"""Offline integrity and lookup checks for the film knowledge library."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.knowledge.loader import aspect_ratio_for, load_library, search, validate_library  # noqa: E402


FRAMINGS = [
    "extreme close-up", "close-up", "medium close-up", "medium shot",
    "medium-wide shot", "wide shot", "extreme wide shot", "two-shot",
    "group shot", "over-the-shoulder", "pov", "high-angle", "low-angle",
    "eye-level", "profile",
]
SCRIPT_TYPES = ["ENV_ONLY", "ENV_CHAR", "ACTION", "VISUAL", "MONTAGE", "INFOGRAPHIC"]
SHOT_CODES = ["WS", "FS", "MS", "MCU", "CU", "ECU"]
BATCH_KEYS = ["ENV", "ENV+CHR", "ENV+CHR+WS", "ENV+CHR+FS", "ENV+CHR+MS",
              "ENV+CHR+MCU", "ENV+CHR+CU", "ENV+CHR+ECU", "ACTION", "VISUAL",
              "MONTAGE", "INFOGRAPHIC"]
STAGES = ["CREATED", "EXTRACTED", "GAPS_PENDING", "READY", "CHAR_DONE", "ENV_DONE",
          "SHOTS_DONE", "BATCHES_DONE"]
CHECK_IDS = ["style", "aspect_ratio", "character_consistency", "appearance",
             "facial_features", "outfit", "posture_gesture", "background",
             "environment_consistency", "background_detail", "character_placement",
             "spatial_understanding", "geometric_understanding", "grid_mapping",
             "xyz_mapping", "prop_detail", "prop_placement", "prop_consistency"]
CATALOGUE = [
    "EWS", "WS", "LS", "FS", "MLS", "COWBOY", "MS", "MCU", "CU", "BCU", "ECU",
    "EYELEVEL", "HIGHANGLE", "LOWANGLE", "TOPANGLE", "BIRDSEYE", "WORMSEYE", "DUTCH",
    "HIPLEVEL", "KNEELEVEL", "OTS", "POV", "DIRTYSINGLE", "CLEANSINGLE", "OTH", "STATIC",
    "PAN", "TILT", "DOLLY", "PUSHIN", "PULLOUT", "TRACKING", "ZOOM", "HANDHELD", "STEADICAM",
    "CRANE", "ARC", "WHIPPAN", "DOLLYZOOM", "DRONE", "SLIDER", "RACKFOCUS", "INSERT",
    "ESTABLISHING", "CUTAWAY", "REACTION", "TWOSHOT", "THREESHOT", "GROUPSHOT", "REVERSE",
    "SILHOUETTE", "FRAMEINFRAME", "REFLECTION", "BROLL",
]
CATALOGUE_ALIASES = """
extreme wide shot|extreme long shot|very wide shot|ews|els|wide shot|wide|long shot|full shot|full body shot|medium long shot|medium wide shot|mws|cowboy shot|american shot|three quarter shot|medium shot|mid shot|medium close-up|medium close up|close-up|close up|closeup|close shot|big close-up|big close up|tight close-up|extreme close-up|extreme close up|detail shot|macro shot|eye level|eye-level shot|straight on|high angle|high-angle shot|low angle|low-angle shot|hero angle|top angle|top shot|top down|top-down shot|overhead|overhead shot|gods eye view|birds eye view|bird's-eye view|birds eye|eagle eye|eagle eye view|eagles eye view|worms eye view|worm's-eye view|worm eye|worm eye view|warm eye|warm eye view|ground level|dutch angle|dutch tilt|canted angle|oblique angle|hip level|hip shot|knee level|knee-level shot|over-the-shoulder|over the shoulder|over-the-shoulder shot|over the shoulder shot|point of view|pov shot|subjective shot|dirty single|dirty single shot|clean single|clean single shot|over the hip|over-the-hip shot|over the hip shot|static shot|static|locked-off|locked off|tripod shot|pan|pan shot|panning shot|tilt|tilt shot|tilt up|tilt down|dolly shot|dolly|push in|push-in|dolly in|pull out|pull-out|pull back|dolly out|tracking shot|tracking|follow shot|follow|trucking shot|zoom|zoom shot|zoom in|zoom out|handheld|handheld shot|steadicam|steadicam shot|gimbal shot|crane shot|crane|jib shot|arc shot|orbit shot|orbit|360 shot|whip pan|swish pan|dolly zoom|vertigo shot|vertigo effect|contra zoom|drone shot|aerial shot|flyover|slider shot|slide shot|slider|rack focus|focus pull|pull focus|insert shot|establishing shot|cutaway|cutaway shot|reaction shot|reaction|two shot|two-shot|three shot|three-shot|group shot|ensemble shot|reverse shot|reverse angle|reverse angle shot|silhouette shot|silhouette|frame within a frame|frame in frame|framed shot|reflection shot|mirror shot|b-roll|b roll|broll|cover shot
""".strip().split("|")
GLOSSARY_IDS = ["PRJ-0001", "PRJ-0001-SCR-v2", "PRJ-0001-SC01", "PRJ-0001-SC01-B001",
                "PRJ-0001-SC01-SH02", "PRJ-0001-SC01-SH02-T03", "PRJ-0001-CHR-001",
                "PRJ-0001-ENV-001", "PRJ-0001-BATCH-0007", "sc1sh2t3", "sc1sh2", "sc1"]
CHECK_GROUPS = ["A", "B", "C", "D", "E", "Global", "Character", "Environment", "Spatial", "Props", "deterministic"]
REUSED = FRAMINGS + SCRIPT_TYPES + SHOT_CODES + BATCH_KEYS + STAGES + CHECK_IDS + CATALOGUE + CATALOGUE_ALIASES + GLOSSARY_IDS + CHECK_GROUPS


def main() -> int:
    checks = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal checks
        checks += 1
        print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" — {detail}" if detail else ""))
        if not ok:
            raise AssertionError(name)

    check("all topic JSON loads without network", len({e["topic"] for e in load_library()}) == 15)
    check("library validates IDs, fields, aliases and conflict links", validate_library() is True)
    records = {e["id"]: e for e in load_library()}
    check("mutually exclusive ratio links resolve to existing entries",
          "ratio_4_3" in records["ratio_16_9"]["conflicts_with"]
          and "ratio_16_9" in records["ratio_4_3"]["conflicts_with"])
    missing = sorted({term for term in REUSED if not search(term)["results"]})
    check("every local reuse term is searchable", not missing, ", ".join(missing[:15]))

    for abbreviation in ("CU", "MCU", "OTS", "ECU"):
        check(f"abbreviation resolves: {abbreviation}", bool(search(abbreviation)["results"]))
    typo = search("mdeium close-up")
    check("misspelling produces a suggestion, not a silent match",
          not typo["results"] and bool(typo["suggestions"]))
    hindi = search("मध्यम शॉट")
    check("unverified Hindi input returns a labeled suggestion, not a silent match",
          not hindi["results"] and hindi.get("draft_suggestion") is True
          and hindi["suggestions"][0]["id"] == "shot_ms")
    ambiguous = search("DOF")
    check("ambiguous abbreviation returns every declared meaning",
          ambiguous["ambiguous"] and {e["id"] for e in ambiguous["results"]}
          == {"depth_of_field", "depth_of_focus"})

    ratio = aspect_ratio_for(1920, 1080)
    check("exact 16:9 dimensions are exact", ratio["name"] == "16:9" and ratio["exact"])
    near = aspect_ratio_for(1376, 768)
    check("1376x768 is near 16:9 but not exact",
          near["name"] == "16:9" and near["exact"] is False and near["difference"] > 0)
    custom = aspect_ratio_for(1376, 768, max_relative_difference=0.001)
    check("far ratio returns custom", custom["name"] == "custom")

    library = load_library()
    check("camera movement entries cannot be confirmed by a still",
          all(e["visible_in_still"] is False for e in library
              if e["category"] == "camera_movement"))
    check("editing entries cannot be confirmed by a still",
          all(e["visible_in_still"] is False for e in library
              if e["category"] == "editing_transition"))
    print(f"PASS all knowledge checks ({checks} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
