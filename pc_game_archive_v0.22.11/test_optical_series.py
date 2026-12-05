import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pcga_optical_series as optical


class OpticalSeriesTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.queue = self.root / "media/metadata-pending"
        self.tv = self.root / "media/library/tv"
        self.tv.mkdir(parents=True)
        self.tracks = {}
        self.discs = []
        self.expected = []
        for number, tracks in enumerate((
            [(2, 5513.55), (1, 4246.91)],
            [(3, 4136.84), (5, 3818.48), (4, 3959.12)],
            [(6, 4764.75), (7, 3742.78)],
        ), 1):
            source = self.queue / f"disc-{number}"
            (source / "extras").mkdir(parents=True)
            media = {
                "title": "John Adams", "layout": "multi-disc-title", "disc_number": number,
                "metadata_status": "provisional", "fingerprint": f"{number:032x}",
                "pcga_disc_structure": {"kind": "bluray-video"},
                "contents": [{"title": "John Adams", "kind": "movie"}],
            }
            (source / optical.MEDIA).write_text(json.dumps(media), encoding="utf-8")
            (source / ".pcga-optical.json").write_text(json.dumps(media), encoding="utf-8")
            self.discs.append(optical.load_disc(source, media))
            for index, (episode, duration) in enumerate(tracks):
                path = source / ("None.mkv" if index == 0 else f"extras/disc{number}_t{index}.mkv")
                path.write_text(f"episode {episode}", encoding="utf-8")
                self.tracks[path] = duration
                self.expected.append((episode, path))
            extra = source / "extras/bonus.mkv"
            extra.write_text(f"disc {number} extra", encoding="utf-8")
            self.tracks[extra] = 2353.1 if number == 3 else 280.28

    def get_plan(self, discs=None):
        discs = self.discs if discs is None else discs
        season = optical.release_catalog(discs)
        return optical.plan(discs, season, {".mkv"}, measure=self.tracks.__getitem__)

    def publish(self, episodes):
        return optical.publish(self.tv, self.tv / "John Adams", self.discs,
                               optical.release_catalog(self.discs), episodes,
                               lambda title, season, number, episode_title: f"S{season:02d}E{number:02d}",
                               lambda directory: (directory / ".pcga-series.json").write_text("{}"))

    def test_measured_discs_identify_seven_episodes_and_keep_extras(self):
        episodes = self.get_plan()
        self.assertEqual([(episode.number, path) for episode, path in episodes], sorted(self.expected))
        destination = self.publish(episodes)
        self.assertEqual(sorted(path.name for path in destination.glob("*.mkv")), [f"S01E{i:02d}.mkv" for i in range(1, 8)])
        self.assertEqual(len(list(destination.glob("extras/*/extras/bonus.mkv"))), 3)
        self.assertEqual(len(list(destination.glob(".pcga-sources/*/.pcga-media.json"))), 3)
        self.assertEqual(list(self.queue.iterdir()), [])

    def test_missing_or_ambiguous_discs_remain_unpublished(self):
        self.assertIsNone(self.get_plan(self.discs[:2]))
        source = self.discs[0].path / "extras/alternate.mkv"
        source.write_bytes(b"alternate")
        self.tracks[source] = 4247
        self.assertIsNone(self.get_plan())

    def test_published_receipt_allows_safe_retry(self):
        episodes = self.get_plan()
        with patch.object(optical, "finish_sources", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.publish(episodes)
        self.assertEqual(len(list(self.queue.iterdir())), 3)
        optical.recover_queue(self.root, self.tv, self.fail)
        self.assertEqual(list(self.queue.iterdir()), [])
        self.assertEqual(len(list(self.tv.glob("*/Season 01/*.mkv"))), 7)

    def test_provider_runtimes_can_identify_another_disc_set(self):
        from urllib.parse import parse_qs, urlparse
        def lookup(url, timeout):
            query = parse_qs(urlparse(url).query)
            if "s" in query:
                self.assertEqual(query["type"], ["series"])
                return {"totalResults": "1", "Search": [{"Type": "series", "Title": "Sample", "imdbID": "tt1234567"}]}
            if "Season" in query:
                return {"Episodes": [{"imdbID": "tt1234501"}, {"imdbID": "tt1234502"}]}
            selected = query["i"][0]
            if selected == "tt1234567":
                return {"Type": "series", "imdbID": selected, "Title": "Sample", "Year": "2021", "totalSeasons": "1"}
            number = int(selected[-1])
            return {"Title": f"Episode {number}", "seriesID": "tt1234567", "Season": "1",
                    "Episode": str(number), "Runtime": f"{44 + number * 4} min"}
        from dataclasses import replace
        discs = [replace(disc, title="Sample") for disc in self.discs[:2]]
        season = optical.provider_catalog(discs, lambda: ("omdb", "fixture"), lookup, 1)
        matched = optical.match_episodes(season, [(1, Path("first.mkv"), 2880), (2, Path("second.mkv"), 3120)], 2)
        self.assertEqual([(episode.number, path.name) for episode, path in matched], [(1, "first.mkv"), (2, "second.mkv")])


if __name__ == "__main__":
    unittest.main()
