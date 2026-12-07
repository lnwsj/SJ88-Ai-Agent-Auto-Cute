"""Safety and non-overlap regression tests for the nonrepeat workflow."""
import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import nonrepeat_workflow as workflow

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'nonrepeat_workflow.py'
ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 64
PlayResY: 96

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,8,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,2,3,3,4,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def sample_plan(root):
    root = Path(root)
    source = str(root / 'source.mp4')
    return {
        'work': str(root), 'fps': 30, 'guard_seconds': .2,
        'clips': 2, 'shots_per_clip': 1,
        'sources': [{'path': source, 'name': 'source.mp4', 'sha256': '0' * 64, 'duration': 20}],
        'pieces': [
            {'id': 'c001_s001', 'clip': 1, 'shot': 1, 'source': 'source.mp4', 'source_path': source, 'start': .5, 'end': 1.5, 'frames': 30, 'duration': 1},
            {'id': 'c002_s001', 'clip': 2, 'shot': 1, 'source': 'source.mp4', 'source_path': source, 'start': 1.7, 'end': 2.7, 'frames': 30, 'duration': 1},
        ],
    }


class PlanSafetyTests(unittest.TestCase):
    def test_valid_nonoverlapping_plan_is_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            workflow.verify_plan(sample_plan(d))

    def test_plan_rejects_hidden_frame_overlap(self):
        with tempfile.TemporaryDirectory() as d:
            plan = sample_plan(d)
            # Each encoded piece is one second, despite this short declared interval.
            plan['pieces'][0]['end'] = 1.0
            plan['pieces'][1]['start'] = 1.2
            plan['pieces'][1]['end'] = 1.7
            with self.assertRaises(ValueError):
                workflow.verify_plan(plan)

    def test_plan_rejects_unregistered_source(self):
        with tempfile.TemporaryDirectory() as d:
            plan = sample_plan(d)
            plan['pieces'][0]['source_path'] = str(Path(d) / 'unregistered.mp4')
            with self.assertRaises(ValueError):
                workflow.verify_plan(plan)

    def test_plan_enforces_configured_guard(self):
        with tempfile.TemporaryDirectory() as d:
            plan = sample_plan(d)
            plan['guard_seconds'] = .5
            with self.assertRaises(ValueError):
                workflow.verify_plan(plan)

    def test_plan_rejects_path_traversal_piece_id(self):
        with tempfile.TemporaryDirectory() as d:
            plan = sample_plan(d)
            plan['pieces'][0]['id'] = '../../escaped'
            with self.assertRaises(ValueError):
                workflow.verify_plan(plan)

    def test_input_identical_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            sources = root / 'input'
            sources.mkdir()
            (sources / 'one.mp4').write_bytes(b'identical')
            (sources / 'two.mp4').write_bytes(b'identical')
            args = argparse.Namespace(input=sources, work=root/'work', clips=1, shots=1, fps=30,
                                      seconds=1, guard=.2, width=128, height=128, encoder='libx264',
                                      picture_only=True)
            info = {'streams': [{'codec_type': 'video'}], 'format': {'duration': '20'}}
            with mock.patch.object(workflow, 'probe', return_value=info):
                with self.assertRaisesRegex(ValueError, 'identical source'):
                    workflow.make_plan(args)
            self.assertFalse((root/'work'/'plan.json').exists())

class ResumeAndVerificationSafetyTests(unittest.TestCase):
    def test_run_refuses_changed_source_and_releases_lock(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            plan = sample_plan(root)
            plan['assets'] = None
            (root / 'source.mp4').write_bytes(b'changed')
            (root / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
            with self.assertRaises(ValueError):
                workflow.execute(argparse.Namespace(work=root))
            self.assertFalse((root / '.running.lock').exists())
            self.assertFalse((root / 'final').exists())

    def test_run_refuses_existing_lock_without_removing_it(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'plan.json').write_text(json.dumps(sample_plan(root)), encoding='utf-8')
            lock = root / '.running.lock'
            lock.write_text('other running process', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                workflow.execute(argparse.Namespace(work=root))
            self.assertEqual(lock.read_text(encoding='utf-8'), 'other running process')

    def test_resume_rejects_complete_ledger_with_missing_pieces(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ('ledger', 'tmp', 'final'):
                (root / name).mkdir()
            plan = sample_plan(root)
            output = root / 'final' / 'clip_001.mp4'
            output.write_bytes(b'not actually a valid video')
            record = {'status': 'complete', 'output_sha256': hashlib.sha256(output.read_bytes()).hexdigest(), 'pieces': []}
            (root / 'ledger' / 'clip_001.json').write_text(json.dumps(record), encoding='utf-8')
            with self.assertRaises((ValueError, RuntimeError)):
                workflow.process_clip(root, plan, 1)

    def test_verify_rejects_output_outside_final_directory(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / 'work'
            root.mkdir()
            for name in ('ledger', 'tmp', 'final'):
                (root / name).mkdir()
            plan = sample_plan(root)
            plan['clips'] = 1
            plan['pieces'] = plan['pieces'][:1]
            source = root / 'source.mp4'
            source.write_bytes(b'source')
            plan['sources'][0]['sha256'] = hashlib.sha256(source.read_bytes()).hexdigest()
            (root / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
            other = Path(d) / 'unrelated.mp4'
            other.write_bytes(b'not the delivered video')
            item = {'id': 'c001_s001', 'tmp_path': str(root / 'tmp' / 'c001_s001.mp4'), 'deleted': True}
            record = {'status': 'complete', 'output_path': str(other), 'output_sha256': hashlib.sha256(other.read_bytes()).hexdigest(), 'pieces': [item]}
            (root / 'ledger' / 'clip_001.json').write_text(json.dumps(record), encoding='utf-8')
            with self.assertRaises((ValueError, RuntimeError)):
                workflow.verify(argparse.Namespace(work=root))


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'requires FFmpeg and FFprobe')
class ExportGateIntegrationTests(unittest.TestCase):
    """Exercise the segment gate with real MP4 files."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.sources = self.root / 'input'
        self.sources.mkdir()
        self.work = self.root / 'work'

    def create_source(self, name='camera-a.mp4', colors=((224, 70, 35), (35, 78, 225))):
        source = self.sources / name
        # The second allocated interval shows a visibly different palette.
        # Raw RGB frames avoid dependence on the behavior of a testsrc filter.
        frames = bytearray()
        for frame in range(40):
            color = colors[frame >= 16]
            for y in range(96):
                for x in range(64):
                    brightness = 24 if ((x + frame * 2) // 9 + y // 12) % 2 else 0
                    frames.extend(channel - brightness for channel in color)
        self.ffmpeg(
            '-f', 'rawvideo', '-pixel_format', 'rgb24', '-video_size', '64x96',
            '-framerate', '10', '-i', 'pipe:0', '-c:v', 'libx264', '-threads', '1',
            '-pix_fmt', 'yuv420p', str(source), input_data=bytes(frames),
        )
        return source

    def ffmpeg(self, *args, input_data=None):
        result = subprocess.run(
            ['ffmpeg', '-nostdin', '-v', 'error', *args],
            input=input_data, capture_output=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))

    def cli(self, action, *args, succeeds=True):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), action, '--work', str(self.work), *args],
            capture_output=True, encoding='utf-8', errors='replace', timeout=45,
        )
        output = f'{result.stdout}\n{result.stderr}'
        if succeeds:
            self.assertEqual(result.returncode, 0, output)
        else:
            self.assertNotEqual(result.returncode, 0, output)
        return output

    def plan(self, shots=1, *, picture_only=True):
        mode = ('--picture-only',) if picture_only else ()
        self.cli(
            'plan', '--input', str(self.sources), '--clips', '2', '--shots', str(shots),
            '--seconds', '1', '--fps', '10', '--width', '64', '--height', '96', *mode,
        )

    def assert_report_has_shots(self, count):
        report = self.work / 'report'
        for name in ('report.html', 'report.md', 'summary.json', 'shot_table.csv', 'source_usage.csv'):
            self.assertTrue((report / name).is_file(), f'missing report/{name}')
        with (report / 'shot_table.csv').open(newline='', encoding='utf-8-sig') as table:
            self.assertEqual(len(list(csv.DictReader(table))), count)
        summary = json.loads((report / 'summary.json').read_text(encoding='utf-8'))
        history = report / 'history' / summary['history_snapshot'] / 'shot_table.csv'
        self.assertEqual(history.read_bytes(), (report / 'shot_table.csv').read_bytes())
        return summary

    def test_export_rejects_tampered_staged_batch_then_publishes_verified_batch(self):
        source = self.create_source()
        original_source_hash = workflow.sha(source)
        self.create_source('camera-b.mp4', colors=((45, 214, 96), (220, 188, 32)))
        self.plan(shots=2)
        self.assert_report_has_shots(4)
        self.cli('run')
        self.assert_report_has_shots(4)
        staging = self.work / 'staging'
        final = self.work / 'final'
        self.assertEqual(sorted(p.name for p in staging.glob('*.mp4')), ['clip_001.mp4', 'clip_002.mp4'])
        self.assertFalse(final.exists())
        self.assertEqual(list((self.work / 'tmp').iterdir()), [])

        plan_file = self.work / 'plan.json'
        plan_bytes = plan_file.read_bytes()
        edited_plan = json.loads(plan_bytes)
        edited_plan['pieces'][-1]['start'] += .1
        edited_plan['pieces'][-1]['end'] += .1
        workflow.verify_plan(edited_plan)
        plan_file.write_text(json.dumps(edited_plan), encoding='utf-8')
        failure = self.cli('export', succeeds=False)
        self.assertIn('ledger plan hash differs', failure)
        self.assertFalse(final.exists())
        self.assert_report_has_shots(4)
        plan_file.write_bytes(plan_bytes)

        staged = staging / 'clip_002.mp4'
        saved_bytes = staged.read_bytes()
        staged.write_bytes(saved_bytes + b'changed after rendering')
        failure = self.cli('export', succeeds=False)
        self.assertIn('output hash changed', failure)
        self.assertFalse(final.exists(), 'a rejected second clip must prevent partial publication')
        self.assert_report_has_shots(4)

        staged.write_bytes(saved_bytes)
        self.cli('export')
        self.assertEqual(sorted(p.name for p in final.glob('*.mp4')), ['clip_001.mp4', 'clip_002.mp4'])
        self.assertEqual((final / staged.name).read_bytes(), saved_bytes)
        self.cli('verify')
        self.assert_report_has_shots(4)
        self.assertEqual(workflow.sha(source), original_source_hash)

    def test_equivalent_images_from_distinct_allocations_can_be_exported(self):
        source = self.create_source()
        clone = self.sources / 'camera-b.mp4'
        self.ffmpeg('-i', str(source), '-map', '0:v:0', '-c:v', 'copy',
                    '-metadata', 'comment=second container with the same frames', str(clone))
        self.assertNotEqual(workflow.sha(source), workflow.sha(clone))
        self.plan()
        plan = json.loads((self.work / 'plan.json').read_text(encoding='utf-8'))
        self.assertEqual({p['source'] for p in plan['pieces']}, {source.name, clone.name})
        self.assertEqual(len({(p['start'], p['end']) for p in plan['pieces']}), 1)
        self.cli('run')
        self.assert_report_has_shots(2)
        self.cli('export')
        receipt = json.loads((self.work / 'export.json').read_text(encoding='utf-8'))
        self.assertEqual(receipt['status'], 'PASS')
        self.assertEqual(receipt['segments_checked'], 2)
        self.assertEqual(receipt['source_overlap_pairs'], 0)
        self.assertEqual(receipt['reused_segment_ids'], [])
        self.assertIs(receipt['export_ready'], True)
        self.assertNotIn('frame_samples_checked', receipt)
        self.assertNotIn('duplicate_pairs', receipt)
        for index in (1, 2):
            path = self.work / 'ledger' / f'clip_{index:03}.json'
            segment, = json.loads(path.read_text(encoding='utf-8'))['pieces']
            self.assertNotIn('samples', segment)
            self.assertNotIn('sample_sha256', segment)

        # Review the published batch using file hashes and media metadata only.
        real_run = subprocess.run

        def run_without_ffmpeg(command, *args, **kw):
            self.assertEqual(Path(command[0]).stem, 'ffprobe', command)
            self.assertFalse({'-count_frames', '-show_frames'} & set(command), command)
            return real_run(command, *args, **kw)

        with mock.patch.object(workflow.subprocess, 'run', side_effect=run_without_ffmpeg):
            workflow.verify(argparse.Namespace(work=self.work))
        self.assertEqual(sorted(p.name for p in (self.work / 'final').glob('*.mp4')),
                         ['clip_001.mp4', 'clip_002.mp4'])
        summary = self.assert_report_has_shots(2)
        self.assertEqual(summary['pre_export_status'], 'PASS')
        self.assertEqual(summary['export_status'], 'PASS')
        self.assertEqual(summary['consumed_once_segments'], 2)

    def test_export_rejects_cross_clip_source_overlap(self):
        self.create_source()
        self.plan()
        self.cli('run')
        plan_file = self.work / 'plan.json'
        plan = json.loads(plan_file.read_text(encoding='utf-8'))
        first, second = plan['pieces']
        self.assertEqual(first['source_path'], second['source_path'])
        second['start'] = first['start'] + .5
        second['end'] = second['start'] + second['duration']
        plan_file.write_text(json.dumps(plan), encoding='utf-8')

        failure = self.cli('export', succeeds=False)
        self.assertIn('overlap', failure)
        self.assertIn(first['id'], failure)
        self.assertIn(second['id'], failure)
        self.assertTrue((self.work / 'staging').is_dir())
        self.assertFalse((self.work / 'final').exists())
        summary = self.assert_report_has_shots(2)
        self.assertEqual(summary['pre_export_status'], 'FAIL')
        self.assertEqual(summary['cross_clip_overlap_pairs'], 1)
        self.assertFalse(summary['export_ready'])

    def test_export_rejects_one_segment_claimed_by_two_clip_receipts(self):
        self.create_source()
        self.plan()
        self.cli('run')
        first_file = self.work / 'ledger' / 'clip_001.json'
        second_file = self.work / 'ledger' / 'clip_002.json'
        first = json.loads(first_file.read_text(encoding='utf-8'))
        second = json.loads(second_file.read_text(encoding='utf-8'))
        second['pieces'][0] = first['pieces'][0]
        second_file.write_text(json.dumps(second), encoding='utf-8')

        failure = self.cli('export', succeeds=False)
        self.assertRegex(failure, r'ledger|segment')
        self.assertTrue((self.work / 'staging').is_dir())
        self.assertFalse((self.work / 'final').exists())
        summary = self.assert_report_has_shots(2)
        self.assertEqual(summary['pre_export_status'], 'FAIL')
        self.assertEqual(summary['reused_segment_ids'], [first['pieces'][0]['id']])
        self.assertFalse(summary['export_ready'])

    def test_picture_first_requires_bound_voice_assets_before_export(self):
        self.create_source()
        self.plan(picture_only=False)
        self.cli('run')
        self.assert_report_has_shots(2)
        manifest_file = self.work / 'picture_manifest.json'
        pictures = json.loads(manifest_file.read_text(encoding='utf-8'))['clips']
        self.assertEqual(len(pictures), 2)
        self.assertFalse((self.work / 'final').exists())
        self.cli('export', succeeds=False)
        self.assertFalse((self.work / 'final').exists())

        audio = self.root / 'voice.wav'
        long_audio = self.root / 'long-voice.wav'
        self.ffmpeg('-f', 'lavfi', '-i', 'sine=frequency=440:duration=0.9', str(audio))
        self.ffmpeg('-f', 'lavfi', '-i', 'sine=frequency=440:duration=2', str(long_audio))
        assets = {}
        for picture, color in zip(pictures, ('navy', 'orange'), strict=True):
            index = picture['clip']
            path = Path(picture['picture_path'])
            self.assertEqual(workflow.sha(path), picture['picture_sha256'])
            self.assertEqual([s['codec_type'] for s in workflow.probe(path)['streams']], ['video'])
            cover = self.root / f'cover-{index}.png'
            self.ffmpeg('-f', 'lavfi', '-i', f'color=c={color}:s=32x16', '-frames:v', '1',
                        '-threads', '1', str(cover))
            subtitle = self.root / f'sub-{index}.ass'
            subtitle.write_text(ASS_HEADER + f'Dialogue: 0,0:00:00.00,0:00:00.60,Default,,0,0,0,,Clip {index}\n',
                                encoding='utf-8')
            assets[str(index)] = {'picture_sha256': picture['picture_sha256'], 'audio': str(audio),
                                  'cover': str(cover), 'subtitle_ass': str(subtitle)}
        asset_file = self.root / 'assets.json'

        def save_assets():
            asset_file.write_text(json.dumps(assets), encoding='utf-8')

        expected_hash = assets['2']['picture_sha256']
        assets['2']['picture_sha256'] = '0' * 64
        save_assets()
        failure = self.cli('finish', '--assets', str(asset_file), succeeds=False)
        self.assertIn('picture', failure.lower())
        self.assertFalse((self.work / 'final').exists())

        assets['2']['picture_sha256'] = expected_hash
        assets['2']['audio'] = str(long_audio)
        save_assets()
        failure = self.cli('finish', '--assets', str(asset_file), succeeds=False)
        self.assertRegex(failure.lower(), r'audio.*(?:long|duration|extend)')
        self.assertFalse((self.work / 'final').exists())

        assets['2']['audio'] = str(audio)
        save_assets()
        self.cli('finish', '--assets', str(asset_file))
        self.assert_report_has_shots(2)
        self.cli('export')
        self.cli('verify')
        final = self.work / 'final'
        self.assertEqual(sorted(p.name for p in final.glob('*.mp4')), ['clip_001.mp4', 'clip_002.mp4'])
        for picture, output in zip(pictures, sorted(final.glob('*.mp4')), strict=True):
            self.assertEqual(workflow.sha(picture['picture_path']), picture['picture_sha256'])
            self.assertEqual({stream['codec_type'] for stream in workflow.probe(output)['streams']},
                             {'video', 'audio'})
        self.assert_report_has_shots(2)


if __name__ == '__main__':
    unittest.main()
