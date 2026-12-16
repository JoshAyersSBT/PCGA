import argparse
import json
import os
from pathlib import Path
import runpy
import struct
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from install import patch_classifier, patch_review, patch_structure
from pcga_bluray_autopublish import chapter_cuts
from pcga_bluray_reference import SUBTYPE
from pcga_discdb import play_items
from pcga_discdb_publish import SUBTYPE as DISCDB_SUBTYPE
import release_version


HERE = Path(__file__).resolve().parent
REPO = HERE.parent
BASELINE = REPO / "installer/payload/pc_game_archive_v0.20.0/components"
OPTICAL_UPDATE = REPO / "pc_game_archive_v0.22.11"


def imported(name, source):
    module = types.ModuleType(name)
    with patch.dict(sys.modules, {name: module, "fcntl": types.ModuleType("fcntl")}):
        exec(compile(source, name, "exec"), module.__dict__)
    return module


class ReferenceIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        patch_22_11 = runpy.run_path(str(OPTICAL_UPDATE / "patch.py"))["classifier"]
        current = patch_22_11((BASELINE / "pcga-classify").read_text(encoding="utf-8"))
        cls.classifier_source = patch_classifier(current)
        cls.review_source = patch_review((BASELINE / "pcga-manual-review").read_text(encoding="utf-8"))
        cls.classifier = imported("fixture_classifier", cls.classifier_source)
        cls.review = imported("fixture_review", cls.review_source)

    def setUp(self):
        archive = tempfile.TemporaryDirectory()
        self.addCleanup(archive.cleanup)
        self.root = Path(archive.name)
        self.item = self.root / "media/metadata-pending/Evangelion disk 3"
        (self.item / "extras").mkdir(parents=True)
        for name in ("None.mkv", "extras/water.mkv", "extras/warning.mkv"):
            (self.item / name).write_bytes(b"fixture")
        self.media = {
            "title": "Evangelion", "volume_label": "EVANGELION_D3", "disc_number": None,
            "layout": "single-title", "kind": "movie", "metadata_status": "provisional",
            "fingerprint": "a" * 64,
            "contents": [{"kind": "movie", "title": "Evangelion"}],
            "pcga_disc_structure": {
                "kind": "bluray-video", "disc_fingerprint": "a" * 64,
                "logical_titles": [{"makemkv_index": 1, "source_file": "00000.mpls", "duration_seconds": 8699}],
                "extracted_title_checks": [
                    {"file": "extras/water.mkv", "makemkv_index": 0, "duration_seconds": 60},
                    {"file": "extras/warning.mkv", "makemkv_index": 2, "duration_seconds": 87},
                    {"file": "None.mkv", "makemkv_index": None, "duration_seconds": 8699.5},
                ],
            },
        }
        self.structure = self.media["pcga_disc_structure"]

    def classify(self, single=False, ordinary_lookup=None, preview=False):
        (self.item / ".pcga-media.json").write_text(json.dumps(self.media), encoding="utf-8")
        argv = argparse.Namespace(
            path=str(self.item) if single else None, json=False, no_move=preview,
            status=False, repair_tv_layout=False, apply=False, optical_series_only=False,
        )
        environment = {"PCGA_ROOT_OVERRIDE": str(self.root), "PCGA_CLASSIFY_SETTLE_SECONDS": "0"}
        with patch.dict(os.environ, environment), patch.dict(sys.modules), \
                patch.object(sys, "path", [str(OPTICAL_UPDATE), *sys.path]), \
                patch.object(self.classifier, "log"), patch.object(self.classifier, "update_optical_dispatch"), \
                patch.object(self.classifier, "enrich_video", side_effect=ordinary_lookup or AssertionError("Unexpected lookup")):
            self.assertEqual(self.classifier.classify(argv), 0)
        return json.loads((self.item / ".pcga-classification.json").read_text(encoding="utf-8"))

    def test_combined_disc_uses_tv_identity_and_preserves_every_file(self):
        result = self.classify()
        self.assertEqual((result["classification"], result["action"], result["subtype"]), ("tv", "review", SUBTYPE))
        self.assertEqual((result["title"], result["provider"], result["provider_id"]),
                         ("Neon Genesis Evangelion", "tvdb", "70350"))
        self.assertEqual(result["episodes"], [{
            "path": "None.mkv", "series": "Neon Genesis Evangelion",
            "season": 1, "episode": 15, "episode_end": 20,
        }])
        self.assertIn("tt0112159", " ".join(result["evidence"]))
        self.assertEqual(len(list(self.item.rglob("*.mkv"))), 3)
        self.assertFalse(list((self.root / "media/library/tv").iterdir()))
        self.assertEqual(self.classify(single=True)["episodes"], result["episodes"])

    def test_manual_review_cannot_number_the_three_source_files_sequentially(self):
        self.classify(single=True)
        item, = self.review.scan_items(self.root)
        self.assertEqual(self.review.review_item_payload(item)["episode_plan"], {"mode": "none", "rows": []})
        selection = {"kind": "tv", "title": "Neon Genesis Evangelion", "year": "1995",
                     "provider": "tvdb", "provider_id": "70350"}
        self.assertIn("needs episode boundaries", self.review.update_selected_metadata(self.item, selection))
        with self.assertRaisesRegex(ValueError, "Split and verify"):
            self.review.promote_tv_item(self.root, self.item, {"episode": "15"}, item.files)
        self.assertEqual(len(list(self.item.rglob("*.mkv"))), 3)

    def test_mismatched_runtime_or_number_uses_the_existing_classifier(self):
        self.structure["logical_titles"][0]["duration_seconds"] = 10151
        self.assertNotEqual(self.classify(single=True, ordinary_lookup=lambda decision, _: decision)["subtype"], SUBTYPE)
        self.structure["logical_titles"][0]["duration_seconds"] = 8699
        self.media["disc_number"] = 1
        self.assertNotEqual(self.classify(single=True, ordinary_lookup=lambda decision, _: decision)["subtype"], SUBTYPE)

    def test_disc_number_must_come_from_the_disc_record_or_volume_label(self):
        self.media.update(title="Evangelion D1", volume_label="BDROM")
        self.structure["logical_titles"][0]["duration_seconds"] = 10151
        self.structure["extracted_title_checks"][-1]["duration_seconds"] = 10151.5
        fallback = self.classify(single=True, ordinary_lookup=lambda decision, _: decision)
        self.assertNotEqual(fallback["subtype"], SUBTYPE)
        self.media["volume_label"] = "EVANGELION_D1"
        self.assertEqual(self.classify(single=True)["episodes"][0]["episode_end"], 7)

    def test_ambiguous_extract_or_confirmed_metadata_uses_existing_classifier(self):
        self.structure["extracted_title_checks"][0]["duration_seconds"] = 8700
        self.assertNotEqual(self.classify(single=True, ordinary_lookup=lambda decision, _: decision)["subtype"], SUBTYPE)
        self.structure["extracted_title_checks"][0]["duration_seconds"] = 60
        self.media["metadata_status"] = "confirmed"
        self.assertNotEqual(self.classify(single=True, ordinary_lookup=lambda decision, _: decision)["subtype"], SUBTYPE)

    def test_patches_are_idempotent(self):
        self.assertEqual(patch_classifier(self.classifier_source), self.classifier_source)
        self.assertEqual(patch_review(self.review_source), self.review_source)
        structure = patch_structure((BASELINE / "pcga-disc-structure").read_text(encoding="utf-8"))
        self.assertEqual(patch_structure(structure), structure)

    def test_portal_and_control_version_updates_are_idempotent(self):
        source = """VERSION = '0.22.16'
INDEX_HTML = \"PORTAL_BUILD_VERSION='0.22.16' <div id=\\\"cc-system-version\\\">0.22.16</div>\"
"""
        portal = release_version.portal(source)
        self.assertEqual(portal.count("0.22.17"), 3)
        self.assertEqual(release_version.portal(portal), portal)
        self.assertEqual(release_version.control(source).count("0.22.17"), 1)
        with self.assertRaisesRegex(ValueError, "Expected PCGA"):
            release_version.portal(source.replace("0.22.16", "0.17.0"))

    def test_disc_2_joins_require_credits_preview_and_tail(self):
        starts = []
        for episode in range(7):
            base = episode * 1403.0
            starts.extend([base, base + 92, base + 663, base + 1322, base + 1387])
        starts.extend([9821, 10149])
        self.assertEqual(chapter_cuts(starts, 10150), [1403 * episode for episode in range(1, 8)])
        starts[4] = 1350
        with self.assertRaisesRegex(ValueError, "unique chapter join"):
            chapter_cuts(starts, 10150)

    def test_disc_2_is_queued_by_a_normal_classification_pass_only(self):
        self.media["volume_label"] = "EVANGELION D2"
        self.structure["logical_titles"][0]["duration_seconds"] = 10150
        self.structure["extracted_title_checks"][-1]["duration_seconds"] = 10150.2
        with patch("pcga_bluray_autopublish.schedule") as schedule:
            self.classify(preview=True)
            schedule.assert_not_called()
            self.classify()
            schedule.assert_called_once()
            root, item, decision, _ = schedule.call_args.args
        self.assertEqual((root, item), (self.root, self.item))
        self.assertEqual((decision.episodes[0]["episode"], decision.episodes[0]["episode_end"]), (8, 14))

    def test_unlisted_series_can_use_exact_pressing_and_physical_play_items(self):
        self.media.update(title="Disc With No Useful Label", volume_label="BDROM")
        items = []
        for clip, seconds in enumerate((1250, 1240, 95)):
            entry = f"{clip:05d}".encode() + b"M2TS" + struct.pack(">HBII", 1, 0, 0, seconds * 45000)
            items.append(struct.pack(">H", len(entry)) + entry)
        body = struct.pack(">HHH", 0, len(items), 0) + b"".join(items)
        playlist = b"MPLS0200" + struct.pack(">I", 32) + bytes(20) + struct.pack(">I", len(body)) + body
        self.structure["discdb_native"] = {"hash": "A" * 32, "playlists": {"00000.mpls": play_items(playlist)}}
        self.structure["logical_titles"][0]["duration_seconds"] = 2585
        self.structure["extracted_title_checks"][-1]["duration_seconds"] = 2585.2
        record = {"title": "Another Series", "year": 2010, "ids": {"imdb": "tt1234567"},
                  "titles": [{"sourceFile": "00000.mpls", "segmentMap": "0,1,2", "duration": "0:43:05",
                              "item": {"type": "Episode", "season": "2", "episode": "5-6"}}]}
        with patch("pcga_discdb.lookup", return_value=[record]), patch("pcga_discdb_publish.schedule") as schedule:
            result = self.classify()
            schedule.assert_called_once()
        self.assertEqual((result["title"], result["subtype"], result["provider_id"]),
                         ("Another Series", DISCDB_SUBTYPE, "tt1234567"))
        self.assertEqual([(r["season"], r["episode"], r["seconds"]) for r in result["episodes"]],
                         [(2, 5, 1250), (2, 6, 1240)])
        record["titles"][0]["segmentMap"] = "0,2,1"
        with patch("pcga_discdb.lookup", return_value=[record]):
            rejected = self.classify(ordinary_lookup=lambda decision, _: decision)
        self.assertNotEqual(rejected["subtype"], DISCDB_SUBTYPE)


if __name__ == "__main__":
    unittest.main()
