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
                                      seconds=1, guard=.2, width=128, height=128, encoder='libx264', assets=None)
            info = {'streams': [{'codec_type': 'video'}], 'format': {'duration': '20'}}
            with mock.patch.object(workflow, 'probe', return_value=info):
                with self.assertRaisesRegex(ValueError, 'identical source'):
                    workflow.make_plan(args)
            self.assertFalse((root/'work'/'plan.json').exists())

    def test_audio_longer_than_montage_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            sources = root / 'input'
            sources.mkdir()
            (sources / 'one.mp4').write_bytes(b'source')
            for filename in ('cover.png', 'audio.wav', 'sub.ass'):
                (root / filename).write_bytes(filename.encode())
            manifest = root/'assets.json'
            manifest.write_text(json.dumps({'1': {'cover': 'cover.png', 'audio': 'audio.wav', 'subtitle_ass': 'sub.ass'}}), encoding='utf-8')
            args = argparse.Namespace(input=sources, work=root/'work', clips=1, shots=1, fps=30,
                                      seconds=1, guard=.2, width=128, height=128, encoder='libx264', assets=manifest)
            def fake_probe(path):
                return {'streams': [{'codec_type': 'audio' if str(path).endswith('.wav') else 'video'}],
                        'format': {'duration': '3' if str(path).endswith('.wav') else '20'}}
            with mock.patch.object(workflow, 'probe', side_effect=fake_probe):
                with self.assertRaisesRegex(ValueError, 'audio is longer'):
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
    """Exercise the CLI with decoded frames and real MP4s, without a GPU or API."""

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

    def plan(self, shots=1):
        self.cli(
            'plan', '--input', str(self.sources), '--clips', '2', '--shots', str(shots),
            '--seconds', '1', '--fps', '10', '--width', '64', '--height', '96',
        )

    def assert_report_has_shots(self, count):
        report = self.work / 'report'
        for name in ('report.html', 'report.md', 'summary.json', 'shot_table.csv', 'source_usage.csv'):
            self.assertTrue((report / name).is_file(), f'missing report/{name}')
        with (report / 'shot_table.csv').open(newline='', encoding='utf-8-sig') as table:
            self.assertEqual(len(list(csv.DictReader(table))), count)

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

    def test_visual_clone_under_different_file_name_cannot_be_exported(self):
        source = self.create_source()
        clone = self.sources / 'camera-b.mp4'
        self.ffmpeg('-i', str(source), '-map', '0:v:0', '-c:v', 'copy',
                    '-metadata', 'comment=second container with the same frames', str(clone))
        self.assertNotEqual(workflow.sha(source), workflow.sha(clone))
        self.plan()
        plan = json.loads((self.work / 'plan.json').read_text(encoding='utf-8'))
        self.assertEqual({p['source'] for p in plan['pieces']}, {source.name, clone.name})
        failure = self.cli('run', succeeds=False)
        self.assertIn('duplicate shot samples', failure)
        for piece in plan['pieces']:
            self.assertIn(piece['id'], failure)
        self.assert_report_has_shots(2)
        summary_file = self.work / 'report' / 'summary.json'
        summary = json.loads(summary_file.read_text(encoding='utf-8'))
        duplicates = summary['visual_duplicate_pairs']
        self.assertEqual(len(duplicates), 1)
        self.assertEqual({duplicates[0]['first'], duplicates[0]['second']}, {p['id'] for p in plan['pieces']})
        self.cli('export', succeeds=False)
        self.assertFalse((self.work / 'final').exists())


if __name__ == '__main__':
    unittest.main()
