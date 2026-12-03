import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'components'))
import tempfile
import unittest
from unittest.mock import Mock

from pcga_soulbeet_bridge import AlbumBridge, SoulbeetError


class AlbumBridgeTests(unittest.TestCase):
    def test_queue_uses_only_server_returned_source_items(self):
        with tempfile.TemporaryDirectory() as cache:
            client = Mock()
            client.album_details.return_value = {'album': {'id': 'album'}}
            client.find_sources.return_value = 'upstream-search'
            client.poll_sources.return_value = {
                'state': 'Completed', 'groups': [{'source': 'peer', 'quality': 'FLAC',
                                                   'items': [{'id': 'remote-song'}]}]}
            client.ensure_album_folder.return_value = {'path': '/music', 'id': 'folder'}
            bridge = AlbumBridge(client, cache)
            token = bridge.start('album')['search']
            result = bridge.poll(token)
            self.assertEqual(result['groups'][0]['source'], 'peer')
            self.assertNotIn('items', result['groups'][0])
            bridge.queue(token, 0)
            client.queue_album.assert_called_once_with([{'id': 'remote-song'}])
            with self.assertRaises(SoulbeetError):
                bridge.queue(token, 0)
            with self.assertRaises(SoulbeetError):
                bridge.queue(token, -1)
            with self.assertRaises(SoulbeetError):
                bridge.queue('../../etc/passwd', 0)


if __name__ == '__main__':
    unittest.main()
