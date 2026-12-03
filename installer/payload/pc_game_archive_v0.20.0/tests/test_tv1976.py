import importlib.util
import json
from pathlib import Path
import types
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

HERE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('upgrade_tv',HERE/'upgrade_tv.py')
upgrade=importlib.util.module_from_spec(spec);spec.loader.exec_module(upgrade)
BASE=HERE/'tools/server-v0.19.75-reference.py'


class EpisodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=upgrade.patched(BASE.read_text(encoding='utf-8'))
        cls.m=types.ModuleType('tv_test');cls.m.__file__=str(BASE)
        exec(compile(cls.source,str(BASE),'exec'),cls.m.__dict__)

    def resolve(self, rows, current=None, status=200):
        current=current or dict(Id='current',Type='Episode',SeriesId='show',ParentIndexNumber=1,IndexNumber=1)
        self.calls=[]
        def request(path,timeout=12):
            self.calls.append(path)
            if '/Users/' in path:data=current
            else:
                args=parse_qs(urlsplit(path).query)
                self.assertEqual(args['UserId'],['user'])
                self.assertEqual(args['Fields'],['Overview,ProviderIds'])
                self.assertNotIn('SortBy',args)
                start=int(args['StartIndex'][0]);data=dict(Items=rows[start:start+100],TotalRecordCount=len(rows))
            return status,{},json.dumps(data).encode()
        with patch.object(self.m,'jellyfin_playback_user',return_value=('user','User')),patch.object(self.m,'jellyfin_request',side_effect=request):
            return self.m.jellyfin_next_episode('current')

    def row(self,id='next',season=1,episode=2,**kw):
        return dict(Id=id,Type='Episode',SeriesId='show',ParentIndexNumber=season,IndexNumber=episode,Name='Next episode',**kw)

    def test_cross_season_and_missing_special_foreign_filter(self):
        result=self.resolve([
            dict(self.row('foreign'),SeriesId='other'),self.row('missing',IsMissing=True),
            self.row('virtual',IsVirtualItem=True),self.row('special',season=0),
            self.row('older',episode=1),self.row('s2',season=2,episode=1)])
        self.assertEqual(result['next_episode']['id'],'s2')

    def test_multi_episode_file_skips_covered_episode(self):
        result=self.resolve([self.row('e2',episode=2),self.row('e3',episode=3)],dict(Id='current',Type='Episode',SeriesId='show',ParentIndexNumber=1,IndexNumber=1,IndexNumberEnd=2))
        self.assertEqual(result['next_episode']['id'],'e3')

    def test_pagination_and_server_order_not_trusted(self):
        rows=[self.row(str(i),episode=i+10) for i in range(101)]+[self.row('nearest')]
        self.assertEqual(self.resolve(rows)['next_episode']['id'],'nearest')
        self.assertEqual(len(self.calls),3)

    def test_duplicate_numbering_requires_manual_choice(self):
        self.assertTrue(self.resolve([self.row('cut1'),self.row('cut2')])['ambiguous'])

    def test_unknown_numbering_and_non_episode_do_not_advance(self):
        for current in [dict(Type='Movie',SeriesId='show'),dict(Type='Episode',SeriesId='show',ParentIndexNumber=True,IndexNumber=1),dict(Type='Episode',SeriesId='show',IndexNumber=1)]:
            self.assertIsNone(self.resolve([self.row()],current)['next_episode'])
        self.assertIsNone(self.resolve([dict(self.row(),IndexNumber='broken')])['next_episode'])

    def test_last_episode_and_jellyfin_failure(self):
        self.assertIsNone(self.resolve([])['next_episode'])
        with self.assertRaises(RuntimeError):self.resolve([],status=503)

    def test_patch_preserves_unrelated_changes_and_is_idempotent(self):
        base=BASE.read_text(encoding='utf-8').replace('VERSION = "0.19.72"','VERSION = "0.19.75"').replace("PORTAL_BUILD_VERSION='0.19.72'","PORTAL_BUILD_VERSION='0.19.75'")+'\n# unrelated 0.19.75 change\n'
        result=upgrade.patched(base)
        self.assertIn('# unrelated 0.19.75 change',result)
        self.assertEqual(upgrade.patched(result),result)

    def test_conflicting_tv_change_refused(self):
        base=BASE.read_text(encoding='utf-8').replace('function hideVideoFinished(){','function hideVideoFinished(){/* locally edited */')
        with self.assertRaisesRegex(ValueError,'no files changed'):upgrade.patched(base)

    def test_invalid_id_rejected_without_request(self):
        with patch.object(self.m,'jellyfin_request') as request:
            with self.assertRaises(ValueError):self.m.jellyfin_next_episode('../../bad')
            request.assert_not_called()

    def test_episode_guide_collects_metadata_and_handles_partial_records(self):
        def request(path,timeout=12):
            args=parse_qs(urlsplit(path).query)
            fields=args.get('Fields',[''])[0].split(',')
            self.assertTrue(set(fields)<= {'ChildCount','Overview','ProviderIds'})
            if '/Seasons?' in path:data={'Items':[{'Id':'season','IndexNumber':1}]}
            elif '/NextUp?' in path:data={'Items':[dict(self.row('cross-season',season=2),SeasonId='season2')]}
            else:data={'Items':[
                dict(self.row('rich'),SeasonId='season',Overview='Summary',RunTimeTicks=6000000000,PremiereDate='2025-01-02T00:00:00Z',CommunityRating=8.2,ProviderIds={'Tvdb':'123'},IndexNumberEnd=3,UserData={'PlaybackPositionTicks':999999999999}),
                dict(self.row('rich'),SeasonId='season'),
                dict(self.row('foreign-season'),SeasonId='wrong'),
                dict(self.row('partial'),IndexNumber='bad',RunTimeTicks='bad',UserData='bad')]}
            return 200,{},json.dumps(data).encode()
        with patch.object(self.m,'jellyfin_playback_user',return_value=('user','User')),patch.object(self.m,'jellyfin_request',side_effect=request):
            guide=self.m.jellyfin_series_guide('show')
        self.assertEqual(len(guide['episodes']),2)
        rich=guide['episodes'][0]
        self.assertEqual(rich['metadata_status'],'complete')
        self.assertEqual(rich['premiere_date'],'2025-01-02')
        self.assertEqual(rich['provider_ids'],{'Tvdb':'123'})
        self.assertEqual(rich['played_percent'],100)
        self.assertEqual(rich['episode_end'],3)
        self.assertEqual(guide['episodes'][1]['metadata_status'],'partial')
        self.assertEqual(guide['next_up']['id'],'cross-season')


if __name__=='__main__':unittest.main()
