import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pcga_disc_repair as repair


class DiscRepairTests(unittest.TestCase):
    def test_uses_the_jellyfin_12_authorization_header(self):
        def open_request(request, timeout):
            self.assertEqual(request.full_url, "http://127.0.0.1:8096/Users")
            self.assertEqual(request.get_header("Authorization"),
                             'MediaBrowser Client="PCGA Disc Repair", Device="PCGA appliance", '
                             'DeviceId="pcga-disc-repair", Version="0.22.14", Token="fixture-only"')
            self.assertIsNone(request.get_header("X-emby-token"))
            return BytesIO(b'[{"Id":"fixture-user"}]')

        from types import SimpleNamespace
        settings = {"jellyfin_port": lambda: 8096, "jellyfin_token": lambda: "fixture-only"}
        with patch.object(repair.runpy, "run_path", return_value=settings), \
                patch.object(repair, "build_opener", return_value=SimpleNamespace(open=open_request)):
            self.assertEqual(repair.Jellyfin().user, "fixture-user")

    def test_play_all_proves_order_independent_of_old_filenames(self):
        first, second, third = map(Path, ("S01E16.mkv", "S01E14.mkv", "S01E15.mkv"))
        play_all, trailer = map(Path, ("S01E23.mkv", "S01E22.mkv"))
        counts = {first: 1422.016, second: 1422.087, third: 1422.048, play_all: 4266.144, trailer: 92.096}
        samples = {file: {f"{file.name}:{i}" for i in range(35)} for file in (first, second, third)}

        def sample(path, start):
            position = round(start / 1422)
            return samples[(first, second, third)[position]] if path == play_all else samples[path]

        inputs = [trailer, second, third, play_all, first]
        self.assertEqual(repair.ordered_playlist(inputs, 3, 1422, counts.__getitem__, sample),
                         ([first, second, third], play_all))
        samples[second] = samples[first]
        with self.assertRaisesRegex(ValueError, "unique episode order"):
            repair.ordered_playlist(inputs, 3, 1422, counts.__getitem__, sample)

    def test_publication_retains_sources_and_can_resume_after_one_move(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            tv = root / "tv"
            discs = [tv / "Kinos Journey D1", tv / "Kinos Journey D2"]
            target = tv / "Combined Series"
            archive = root / "repair"
            archive.mkdir()
            mapping = {}
            for index, disc in enumerate(discs, 1):
                disc.mkdir(parents=True)
                source = disc / "episode.mkv"
                source.write_bytes(bytes([index]))
                (disc / "play-all.mkv").write_bytes(b"original authored playlist")
                mapping[source] = Path("Season 01") / f"S01E{index:02d}.mkv"
            receipt = {"target": target.name, "sources": [disc.name for disc in discs], "watch_state": {}, "complete": False}
            repair.prepare(archive, mapping, repair.KINO, receipt)
            discs[0].rename(archive / "originals" / discs[0].name)
            repair.publish(tv, target, archive, receipt)
            self.assertEqual(json.loads((archive / "receipt.json").read_text()), receipt)
            for index, disc in enumerate(discs, 1):
                backup = archive / "originals" / disc.name
                self.assertFalse(disc.exists())
                self.assertEqual((backup / "play-all.mkv").read_bytes(), b"original authored playlist")
                self.assertTrue((target / "Season 01" / f"S01E{index:02d}.mkv").samefile(backup / "episode.mkv"))

    def test_restore_watch_state_verifies_the_per_user_write(self):
        class JellyfinStub:
            def __init__(self):
                self.users = {}

            def request(self, path, **kwargs):
                self.refreshed = path == "/Library/Refresh"

            def shows(self):
                return [{"Id": "repaired", "Path": "/tv/Combined"}]

            def episodes(self, show):
                return [{"Id": str(i), "Path": f"/tv/Combined/Season 01/S01E{i:02d}.mkv",
                         "IndexNumber": i, "ParentIndexNumber": 1} for i in range(1, 13)]

            def userdata(self, user, item, value=None):
                if value is not None:
                    self.users[user, item] = value
                return self.users.get((user, item), {})

        with TemporaryDirectory() as directory:
            receipt_path = Path(directory) / "receipt.json"
            resume = {"PlaybackPositionTicks": 1200000000}
            receipt = {"target": "Combined", "sources": ["old1", "old2"], "complete": False,
                       "watch_state": {"user-id": {"transfers": {"S01E10.mkv": resume}}}}
            stub = JellyfinStub()
            repair.verify_library(stub, receipt_path, receipt)
            self.assertTrue(stub.refreshed)
            self.assertEqual(stub.users, {("user-id", "10"): resume})
            self.assertTrue(json.loads(receipt_path.read_text())["complete"])


if __name__ == "__main__":
    unittest.main()
