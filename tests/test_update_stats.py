import collections
import datetime as dt
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import xml.etree.ElementTree as ET
from scripts import update_stats as stats

USER = {'public_repos': 1, 'followers': 2}
REPO = {'name': 'demo', 'full_name': 'example/demo', 'owner': {'login': 'example'},
        'language': 'Python', 'stargazers_count': 1, 'fork': False, 'archived': False, 'private': False}
CAL = {'totalContributions': 3, 'weeks': [{'contributionDays': [
    {'date': '2026-12-01', 'weekday': 2, 'contributionCount': 1},
    {'date': '2026-12-02', 'weekday': 3, 'contributionCount': 2},
]}]}


class ProfileTests(unittest.TestCase):
    def test_markdown_counts_links_and_languages(self):
        result = stats.render_markdown(USER,[REPO],{'Python': 3,'C++': 1},CAL)
        self.assertRegex(result, r'assets/generated/activity-[0-9a-f]{24}\.svg')
        self.assertRegex(result, r'assets/generated/languages-[0-9a-f]{24}\.svg')
        self.assertRegex(result, r'assets/generated/contributions-[0-9a-f]{24}\.svg')
        self.assertIn('3 contributions across 2 calendar days', result)
        self.assertNotIn('| Language | Share |', result)
        self.assertNotIn('LANGUAGE HISTORY', stats.render_languages({'Python':3,'C++':1}))
        self.assertNotIn('Source-code bytes', stats.render_languages({'Python':3,'C++':1}))

    def test_calendar_svg_valid(self):
        root = ET.fromstring(stats.render_calendar(CAL))
        titles = [x.text for x in root.iter('{http://www.w3.org/2000/svg}title')]
        self.assertIn('2026-12-01: 1',titles)
        self.assertIn('2026-12-02: 2',titles)

    def test_calendar_rejects_inconsistent_total(self):
        with self.assertRaisesRegex(ValueError,'total'):
            stats.render_calendar({**CAL,'totalContributions':9})

    def test_stable_readme_preserves_manual_content(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'assets').mkdir()
            readme = root/'README.md'
            readme.write_text('Manual header\n'+stats.START+'\nOld data\n'+stats.END+'\nManual footer\n', encoding='utf-8')
            stats.update(USER,[REPO],{'Python':1},CAL,root)
            first = readme.read_bytes()
            mtime = readme.stat().st_mtime_ns
            stats.update(USER,[REPO],{'Python':1},CAL,root)
            self.assertEqual(first,readme.read_bytes())
            self.assertEqual(mtime,readme.stat().st_mtime_ns)
            self.assertIn(b'Manual header',first)
            self.assertIn(b'Manual footer',first)

    def test_invalid_markers_preserve_existing_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'assets').mkdir()
            (root/'README.md').write_text('Missing markers',encoding='utf-8')
            (root/'assets'/'contributions.svg').write_text('old',encoding='utf-8')
            with self.assertRaises(ValueError):
                stats.update(USER,[REPO],{},CAL,root)
            self.assertEqual((root/'assets'/'contributions.svg').read_text(),'old')

    @patch.object(stats,'request')
    def test_collect_only_public_owned_and_no_fork_language(self, request):
        fork = {**REPO,'name':'fork','full_name':'example/fork','fork':True}
        private = {**REPO,'name':'private','full_name':'example/private','private':True}
        other = {**REPO,'name':'other','full_name':'other/other','owner':{'login':'other'}}
        request.side_effect = [USER,[REPO,fork,private,other],{'Python':42},
            {'data':{'user':{'contributionsCollection':{'contributionCalendar':CAL}}}}]
        _, repos, languages, _ = stats.collect('example')
        self.assertEqual([r['name'] for r in repos],['demo','fork'])
        self.assertEqual(languages,collections.Counter({'Python':42}))
        self.assertEqual(request.call_args_list[2].args[0],'/repos/example/demo/languages')

    @patch.dict(os.environ,{'GH_TOKEN':'test-token'})
    @patch.object(stats.time,'sleep')
    @patch.object(stats.urllib.request,'urlopen')
    def test_transient_retry(self,urlopen,sleep):
        urlopen.side_effect = [urllib.error.URLError('offline'),io.BytesIO(b'{"ok":true}')]
        self.assertEqual(stats.request('/test'),{'ok':True})
        sleep.assert_called_once()

    @patch.dict(os.environ,{'GH_TOKEN':'test-token'})
    @patch.object(stats.time,'sleep')
    @patch.object(stats.urllib.request,'urlopen')
    def test_invalid_token_no_retry(self,urlopen,sleep):
        urlopen.side_effect = urllib.error.HTTPError('https://api.github.com/test',401,'Unauthorized',{},None)
        with self.assertRaisesRegex(RuntimeError,'401'):
            stats.request('/test')
        sleep.assert_not_called()

    def test_history_retains_previously_observed_languages(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'history.json'
            path.write_text('["Java", "Python"]',encoding='utf-8')
            self.assertEqual(stats.observed_languages(path,{'C++':7,'Python':2,'Zero':0}),['C++','Java','Python'])

    def test_language_svg_all_languages_and_animation(self):
        result = stats.render_languages({f'Lang{i}':i+1 for i in range(15)})
        root = ET.fromstring(result)
        labels = [e.text for e in root.iter('{http://www.w3.org/2000/svg}title')]
        self.assertIn('Lang0',labels)
        self.assertIn('Lang14',labels)
        self.assertIn('prefers-reduced-motion',result)

    def test_empty_languages_and_escaping(self):
        result = stats.render_markdown(USER,[REPO],{},CAL,['A&B|X'])
        self.assertIn('No current language data',result)
        self.assertIn('No current language data reported.',stats.render_languages({},['A&B|X']))

    def test_activity_svg_real_counts(self):
        result = stats.render_activity(USER,[REPO],CAL)
        root = ET.fromstring(result)
        desc = root.find('{http://www.w3.org/2000/svg}desc').text
        self.assertEqual(desc,'PUBLIC REPOS: 1, FOLLOWERS: 2, REPO STARS: 1, CONTRIBUTIONS: 3')
        self.assertIn('PUBLIC REPOS',result)

    def test_month_label_and_dates(self):
        result = stats.render_calendar(CAL)
        self.assertIn('>Dec</text>',result)
        self.assertIn('2 days',result)


    def test_generated_paths_and_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'README.md').write_text(stats.START+'\n'+stats.END, encoding='utf-8')
            stats.update(USER,[REPO],{'Python':1},CAL,root)
            files = set((root/'assets/generated').glob('*.svg'))
            self.assertEqual(len(files),3)
            for path in files:
                self.assertIn(path.relative_to(root).as_posix(), (root/'README.md').read_text())
                self.assertEqual(path.relative_to(root).as_posix(),stats.generated_path(path.name.split('-')[0],path.read_text()))
            keep = root/'assets/generated/manual.svg'
            keep.write_text('manual',encoding='utf-8')
            stats.update({**USER,'public_repos':2},[REPO],{'Python':1},CAL,root)
            new_files = set((root/'assets/generated').glob('*.svg')) - {keep}
            self.assertEqual(len(new_files),3)
            self.assertEqual(len(files & new_files),2)
            self.assertTrue(keep.exists())
            self.assertFalse(next(iter(files-new_files)).exists())

    def test_public_count_uses_api_not_private_list(self):
        result = stats.render_activity({'public_repos':7,'followers':2},[REPO,{**REPO,'private':True}],CAL)
        self.assertIn('PUBLIC REPOS: 7',result)
        self.assertNotIn('Stars: public',result)

    def test_logo_and_clean_language_card(self):
        result = stats.render_languages({'Python':1},['Java','Python'])
        self.assertIn('data:image/svg+xml;base64,',result)
        for label in ('LANGUAGE HISTORY','All observed languages','Source-code bytes','Tracker history only'):
            self.assertNotIn(label,result)
        self.assertIn('100.0%',result)

if __name__ == '__main__':
    unittest.main()
